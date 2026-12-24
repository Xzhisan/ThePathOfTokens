"""Join response meters to their originating models without persisting chat content."""
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib

AUTO = 'codex-auto-review'
VERSION = 1


def digest(value):
    if isinstance(value, str) and 0 < len(value) <= 512:
        return hashlib.blake2s(value.encode(), digest_size=16).hexdigest()


def prepare(db):
    db.execute('CREATE TABLE IF NOT EXISTS model_response_ids (id BLOB PRIMARY KEY, owner TEXT NOT NULL) WITHOUT ROWID')
    db.execute('CREATE INDEX IF NOT EXISTS model_response_owner ON model_response_ids(owner)')


@contextmanager
def checkpoint(db, key, reset):
    """Replace identities and the file cursor in the same transaction, even after a failed scan."""
    db.execute('SAVEPOINT model_file')
    try:
        if reset:
            db.execute('DELETE FROM model_response_ids WHERE owner=?', (key,))

        def claim(identity):
            return db.execute('INSERT OR IGNORE INTO model_response_ids VALUES(?,?)',
                              (bytes.fromhex(identity), key)).rowcount == 1
        yield claim
    except BaseException:
        db.execute('ROLLBACK TO model_file')
        raise
    finally:
        db.execute('RELEASE model_file')


def root_model(owners, turn, name):
    if not turn or not name or name in (AUTO, 'unknown'):
        return
    if owners.setdefault(turn, name) != name:
        owners[turn] = ''  # An ambiguous root is never assigned by time or proximity.


def register(state, day, amount, name, turn, root):
    if name == AUTO:
        if root and root != turn:
            reviews = state.setdefault('reviewRoots', {}).setdefault(day, {})
            reviews[root] = reviews.get(root, 0) + amount
    elif turn:
        root_model(state.setdefault('turnModels', {}), turn, name)


class Reviews:
    """Pure attribution. These counts are already included in the Codex provider total."""
    def __init__(self):
        self.owners = {}
        self.roots = defaultdict(Counter)

    def add(self, state):
        for turn, name in state.get('turnModels', {}).items():
            if not name:
                self.owners[turn] = ''
            else:
                root_model(self.owners, turn, name)
        for day, entries in state.get('reviewRoots', {}).items():
            self.roots[day].update(entries)

    def by_day(self):
        result = defaultdict(Counter)
        for day, roots in self.roots.items():
            for root, amount in roots.items():
                model = self.owners.get(root)
                if model and amount > 0:
                    result[day][model] += amount
        return dict(result)


def settle(state, amount, increment):
    """A response and its following legacy count describe the same work.

    Continue advancing the old cumulative cursor for mixed and incremental logs.
    A compaction may have a response of its own and no corresponding token_count.
    """
    if amount <= 0:
        return 0
    if state.pop('reviewCarry', False):
        return 0
    paid = state.pop('responsePending', 0)
    last = state.pop('responseLast', None)
    if not paid:
        return amount
    if increment is None or increment == last or amount >= paid + increment:
        return max(0, amount - paid)
    # Some clients omit the counter for compaction. A later unrelated legacy
    # increment must still be billed if there is no matching independent response.
    return amount
