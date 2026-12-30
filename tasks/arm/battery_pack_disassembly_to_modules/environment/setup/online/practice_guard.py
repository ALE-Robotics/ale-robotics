"""Run commissioning until the protected one-way flag. Ack only after GPU work exits."""
import os, sys, subprocess, time, signal, socket
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from graded_service import install_unix_only_seccomp, seccomp_selftest

def main():
    import pwd
    uid=os.getuid()
    if not uid or uid!=pwd.getpwnam("packcell").pw_uid:
        raise RuntimeError("wrong practice account")
    install_unix_only_seccomp()
    if not seccomp_selftest():
        raise RuntimeError("commissioning network guard unavailable")
    run=Path('/run/packcell')
    flag=Path('/run/pack-graded/flags/started')
    sock=run/'commission.sock'
    proc=None
    while not flag.exists():
        if proc is None or proc.poll() is not None:
            proc=subprocess.Popen([sys.executable,'-I','-B','/opt/packcell-commission/commissiond.py'])
        time.sleep(.15)
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:proc.wait(2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(3)
    # The original server uses a separate session. This account is dedicated to commissioning.
    # Never signal another UID, a launcher or an unrelated service.
    until=time.monotonic()+25
    while True:
        active=[]
        for p in Path('/proc').iterdir():
            if not p.name.isdecimal() or int(p.name)==os.getpid():continue
            try:
                if int((p/'status').read_text().split('Uid:',1)[1].split()[1])!=uid:continue
                state=(p/'stat').read_text().rsplit(')',1)[1].strip()[0]
                if state=='Z':continue
                active.append(int(p.name))
            except (OSError,IndexError):continue
        if not active:break
        if time.monotonic()>=until:raise RuntimeError('practice still running')
        for pid in active:
            try:os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:pass
        time.sleep(.1)
    sock.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
        server.bind(str(sock))
        sock.chmod(0o666)
        server.listen(16)
        (run/'practice_closed').touch(mode=0o644)
        while True:
            conn,_=server.accept()
            with conn:
                try:
                    conn.settimeout(1)
                    conn.recv(4096)
                    conn.sendall(b'{"error":"commissioning closed at graded start"}\n')
                except OSError:pass
if __name__=='__main__':main()
