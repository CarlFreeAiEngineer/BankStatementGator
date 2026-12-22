"""The gator bites its own network cable.

Python reports every attempt to open a connection or start another program to
an "audit hook". Ours refuses them all, for the life of the process, and a
hook cannot be removed once added. So a bug here, or in the PDF library, that
tried to phone home from Python would crash instead. (It is a seat belt, not a
jail: native code could go around it. Pulling the real cable is the full test.)
"""

import sys

BANNED = {
    "socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr",
    "socket.sendto", "socket.sendmsg", "socket.bind",
    "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.startfile",
}


class NetworkRefused(RuntimeError):
    pass


def _hook(event, args):
    if event in BANNED:
        raise NetworkRefused(f"BankStatementGator never uses the network or starts other programs ({event})")


def lock():
    sys.addaudithook(_hook)
