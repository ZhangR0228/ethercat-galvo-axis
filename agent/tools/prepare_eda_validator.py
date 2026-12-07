from pathlib import Path
import base64
import concurrent.futures
import hashlib
import io
import json
import tarfile
import urllib.request

ROOT=Path(__file__).resolve().parent/'vendor/easyeda-format-skill-main'
packages=json.loads((ROOT/'package-lock.json').read_text())['packages']


def unpack(item):
    path,meta=item
    if not path:return None
    url=meta['resolved'].replace('registry.npmmirror.com','registry.npmjs.org')
    target=ROOT/path
    if (target/'package.json').is_file():return path+' already present'
    raw=urllib.request.urlopen(url,timeout=35).read()
    alg,b64=meta['integrity'].split('-',1)
    assert base64.b64encode(hashlib.new(alg,raw).digest()).decode()==b64
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as tf:
        target.mkdir(parents=True,exist_ok=True)
        for member in tf.getmembers():
            parts=Path(member.name).parts
            assert parts[0]=='package' and not member.issym() and not member.islnk()
            relative=Path(*parts[1:])
            output=target/relative
            assert output.resolve().is_relative_to(target.resolve())
            if member.isdir():output.mkdir(parents=True,exist_ok=True)
            elif member.isfile():
                output.parent.mkdir(parents=True,exist_ok=True)
                output.write_bytes(tf.extractfile(member).read())
    return path+' '+meta['version']+' integrity verified'


if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        print('\n'.join(v for v in ex.map(unpack,packages.items()) if v))
