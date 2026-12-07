"""Recover one committed file to a separate review directory; never overwrite current work."""
from pathlib import Path
import argparse, subprocess, datetime

root=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('revision',help='Commit or tag, e.g. before-latest-cleanup-20261113')
parser.add_argument('file',help='Repository-relative file path as it existed in that revision')
args=parser.parse_args()
if args.revision.startswith('-'):parser.error('Invalid revision')
rel=Path(args.file.replace('\\','/'))
if rel.is_absolute() or '..' in rel.parts:parser.error('File must stay within the repository')
git=['git','-c','safe.directory='+root.as_posix(),'-C',str(root)]
revision=subprocess.check_output(git+['rev-parse','--verify',args.revision+'^{commit}'],text=True).strip()
content=subprocess.check_output(git+['show',revision+':'+rel.as_posix()])
dest=root/'历史版本'/'恢复预览'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S')/rel
if not dest.resolve().is_relative_to(root):raise ValueError('Restore target outside workspace')
dest.parent.mkdir(parents=True,exist_ok=True)
with dest.open('xb') as f:f.write(content)
print(dest)
