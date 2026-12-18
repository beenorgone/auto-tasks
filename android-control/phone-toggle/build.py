#!/usr/bin/python3
"""Build the phone-only toggle using cached official SDK tools and local signing."""
from pathlib import Path
import subprocess,os,secrets,urllib.request,zipfile,hashlib,io
BASE=Path(__file__).resolve().parent
SDK=Path.home()/'.local/share/android-control-build'
STATE=Path.home()/'.local/state/android-control'
BUILD=BASE/'build'

def run(*args):subprocess.run([str(v) for v in args],check=True)
def sdk():
    packages=[('tools','build-tools_r30.0.3-linux.zip','2076ea81b5a2fc298ef7bf85d666f496b928c7f1'),('platform','platform-35_r02.zip','0bb560a90a7a2cbd0dd8348224d518b638fe7949')]
    for name,url,sha in packages:
        target=SDK/name
        marker=target/('android-11/lib/apksigner.jar' if name=='tools' else 'android-35/android.jar')
        if marker.exists():continue
        target.mkdir(parents=True,exist_ok=True)
        raw=urllib.request.urlopen('https://dl.google.com/android/repository/'+url,timeout=120).read()
        if hashlib.sha1(raw).hexdigest()!=sha:raise RuntimeError('Official SDK checksum mismatch')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for member in z.infolist():
                path=target/member.filename
                if not path.resolve().is_relative_to(target.resolve()):raise RuntimeError('Unsafe SDK path')
                z.extract(member,target)
                if not member.is_dir() and member.external_attr>>16&0o111:path.chmod(0o755)


    modern=SDK/'aapt2-modern'
    if not modern.exists():
        url='https://dl.google.com/dl/android/maven2/com/android/tools/build/aapt2/8.6.1-11315950/aapt2-8.6.1-11315950-linux.jar'
        raw=urllib.request.urlopen(url,timeout=60).read()
        if hashlib.sha1(raw).hexdigest()!='ab3cd0771ff191abb65decd83b99fb6ba795ca02':raise RuntimeError('aapt2 checksum mismatch')
        modern.write_bytes(zipfile.ZipFile(io.BytesIO(raw)).read('aapt2'));modern.chmod(0o755)


    dexer=SDK/'r8-modern.jar'
    if not dexer.exists():
        url='https://dl.google.com/dl/android/maven2/com/android/tools/r8/8.6.27/r8-8.6.27.jar'
        raw=urllib.request.urlopen(url,timeout=60).read()
        if hashlib.sha1(raw).hexdigest()!='bda57e191d59c317ca357b94fd0244fe13a4bed7':raise RuntimeError('D8 checksum mismatch')
        dexer.write_bytes(raw)

def main():
    sdk();tools=SDK/'tools/android-11';android=SDK/'platform/android-35/android.jar'
    for name in ('classes','generated','dex','tests'):(BUILD/name).mkdir(parents=True,exist_ok=True)
    run(SDK/'aapt2-modern','compile','--dir',BASE/'res','-o',BUILD/'resources.zip')
    run(SDK/'aapt2-modern','link','-o',BUILD/'resources.apk','-I',android,'--manifest',BASE/'AndroidManifest.xml','--java',BUILD/'generated','--version-code','2','--version-name','1.1',BUILD/'resources.zip')
    sources=list((BASE/'src').rglob('*.java'))+list((BUILD/'generated').rglob('*.java'))
    run('java','com.sun.tools.javac.Main','-source','8','-target','8','-encoding','UTF-8','-classpath',android,'-d',BUILD/'classes',*sources)
    run('java','com.sun.tools.javac.Main','-encoding','UTF-8','-d',BUILD/'tests',BASE/'src/local/androidcontrol/debug/DebugPolicy.java',BASE/'tests/DebugPolicyTest.java')
    run('java','-cp',BUILD/'tests','DebugPolicyTest')
    run('java','-cp',SDK/'r8-modern.jar','com.android.tools.r8.D8','--lib',android,'--min-api','26','--output',BUILD/'dex',*list((BUILD/'classes').rglob('*.class')))
    unsigned=BUILD/'unsigned.apk';unsigned.write_bytes((BUILD/'resources.apk').read_bytes())
    with zipfile.ZipFile(unsigned,'a',compression=zipfile.ZIP_DEFLATED) as z:z.write(BUILD/'dex/classes.dex','classes.dex')
    run(tools/'zipalign','-f','4',unsigned,BUILD/'aligned.apk')
    STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    password=STATE/'phone-toggle-signing.pass';key=STATE/'phone-toggle-signing.jks'
    if not password.exists():
        fd=os.open(password,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:f.write(secrets.token_urlsafe(32))
    if not key.exists():
        run('/usr/lib/jvm/java-11-openjdk-amd64/bin/keytool','-genkeypair','-keystore',key,'-storepass:file',password,'-keypass:file',password,'-alias','phone-toggle','-keyalg','RSA','-keysize','2048','-validity','3650','-dname','CN=Android Control Local')
        key.chmod(0o600)
    apk=BUILD/'USB-Debug.apk'
    run('java','-jar',tools/'lib/apksigner.jar','sign','--ks',key,'--ks-key-alias','phone-toggle','--ks-pass','file:'+str(password),'--out',apk,BUILD/'aligned.apk')
    run('java','-jar',tools/'lib/apksigner.jar','verify','--verbose',apk)
    print('APK:',apk)
if __name__=='__main__':main()
