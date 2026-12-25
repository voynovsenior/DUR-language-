"""Extract a bounded native subset of the pinned official Swift 6.2.3 Debian12 SDK."""
import argparse, hashlib, json, pathlib, shutil, tarfile
p=argparse.ArgumentParser()
p.add_argument('archive',type=pathlib.Path); p.add_argument('destination',type=pathlib.Path)
a=p.parse_args(); archive=a.archive.resolve(strict=True); dst=a.destination.resolve()
with archive.open('rb') as f:
    assert hashlib.file_digest(f,'sha256').hexdigest()=='d47b7416f68e75b3b8ed538c939dc6e5a9e9a8de2d605389661d2ef31e75b772'
dst.mkdir(parents=True,exist_ok=False)
bins={'swift','swiftc','swift-driver','swift-frontend','swift-autolink-extract','swift-plugin-server','clang','clang++','clang-17','lld','ld.lld','llvm-ar','llvm-ranlib','swift-demangle'}
size=0;names=[]
with tarfile.open(archive,'r|gz') as t:
    for m in t:
        parts=m.name.split('/'); rel='/'.join(parts[1:])
        assert parts[0]=='swift-6.2.3-RELEASE-debian12'
        keep=(rel.startswith('usr/lib/swift/') and not rel.startswith('usr/lib/swift/embedded/')) or rel.startswith('usr/lib/clang/') or rel.startswith('usr/libexec/swift/') or (parts[1:3]==['usr','bin'] and len(parts)==4 and parts[3] in bins) or rel in ('LICENSE.txt','usr','usr/bin','usr/lib','usr/lib/swift','usr/lib/clang','usr/libexec','usr/libexec/swift')
        if not keep:continue
        if size+m.size>2_000_000_000 or shutil.disk_usage(dst).free-m.size<3_000_000_000:
            raise SystemExit('Swift extraction cap/headroom reached')
        t.extract(m,dst,filter='data'); size+=m.size;names.append(m.name)
print(json.dumps({'selected_regular_bytes':size,'selected_members':len(names),'remaining_disk_bytes':shutil.disk_usage(dst).free},indent=2))
