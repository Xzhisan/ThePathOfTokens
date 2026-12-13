"""Build a single offline HTML file; no third-party dependencies."""
from pathlib import Path
import json,sys
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/"src"))
from sample import make
out=root/"build";out.mkdir(exist_ok=True)
payload=json.dumps(make(),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
(root/"fixtures").mkdir(exist_ok=True)
(root/"fixtures/demo.json").write_text(payload+'\n',encoding='utf-8')
page=(root/'src/dashboard.html').read_text('utf-8')
for key,content in [('DATA',payload),('STYLE',(root/'src/dashboard.css').read_text('utf-8')),('LOGIC',(root/'src/dashboard.js').read_text('utf-8'))]:
    slot='/* '+key+' */'
    assert page.count(slot)==1
    page=page.replace(slot,content)
(out/'Herdr.html').write_text(page,encoding="utf-8")
print("Standalone HTML",len(page.encode('utf8')),"bytes")
