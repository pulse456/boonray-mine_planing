from pathlib import Path
import hashlib
import json
import shutil

W=Path(__file__).resolve().parent

def main():
    source=W/'delivery/两工况瓶颈感知调度方法正式验证与经济性报告.docx'
    review=json.loads((W/'qa_final/visual_review.json').read_text(encoding='utf-8'))
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    assert review['passed'] and review['source_sha256']==digest
    target=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\返场保护修正后两工况正式比较_20261021')
    target.mkdir(parents=True,exist_ok=True)
    out=target/source.name
    if out.exists():assert hashlib.sha256(out.read_bytes()).hexdigest()==digest
    else:shutil.copy2(source,out)
    assert hashlib.sha256(out.read_bytes()).hexdigest()==digest
    print(json.dumps({'docx':str(out),'sha256':digest},ensure_ascii=False))

if __name__=='__main__':main()
