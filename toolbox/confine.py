"""confine.py FOLDER COMMAND...: runs a command that can write only in FOLDER and has no network.

For computers where Claude Code's own sandbox cannot start, because the system does not let bwrap
make one. Landlock and seccomp need no permission: a process only gives up what it could do, and
everything it starts is bound the same. If any of it cannot be set up, the command does not run.

Reading stays free. Before Landlock 6 (Linux 6.12) other programs of the user can be sent signals.
"""
import ctypes
import os
import platform
import signal
import struct
import sys

LANDLOCK_CREATE, LANDLOCK_ADD, LANDLOCK_RESTRICT = 444, 445, 446  # the same on every architecture
EXECUTE, WRITE_FILE, READ_FILE, READ_DIR, TRUNCATE, IOCTL_DEV = 1, 1 << 1, 1 << 2, 1 << 3, 1 << 14, 1 << 15

EPERM = 1
KILL, ALLOW, REFUSE, PRETEND = 0x80000000, 0x7FFF0000, 0x00050000 | EPERM, 0x00050000
LOAD, EQUALS, AT_LEAST, RETURN = 0x20, 0x15, 0x35, 0x06
TIOCSTI, TIOCLINUX = 0x5412, 0x541C  # typing into the terminal the app was started from

# Refused: socket, io_uring_setup (makes sockets too), ptrace, unshare, setns, add_key, request_key, keyctl
# Pretended: chmod, chown, utime, setxattr and removexattr in all their forms. Landlock does not guard
# them, and refusing them would break every program that copies a file with its times.
MACHINES = {
    "x86_64": (0xC000003E, 16, (41, 425, 101, 272, 308, 248, 249, 250),
               (90, 91, 268, 452, 92, 93, 94, 260, 132, 235, 261, 280, 188, 189, 190, 197, 198, 199, 463, 466, 469)),
    "aarch64": (0xC00000B7, 29, (198, 425, 117, 97, 268, 217, 218, 219),
                (52, 53, 452, 54, 55, 88, 5, 6, 7, 14, 15, 16, 463, 466, 469)),
}

libc = ctypes.CDLL(None, use_errno=True)


def stop(what: str) -> None:
    sys.exit(f"confine: {what}: {os.strerror(ctypes.get_errno())}")


def landlock(number: int, *args) -> int:
    got = libc.syscall(ctypes.c_long(number), *args)
    if got < 0:
        stop("Landlock")
    return got


def guard_files(folder: str) -> None:
    version = landlock(LANDLOCK_CREATE, None, ctypes.c_size_t(0), 1)
    if version < 3:
        sys.exit("confine: this Linux is too old")  # files elsewhere could be emptied
    writing = (IOCTL_DEV * 2 if version >= 5 else IOCTL_DEV) - 1 & ~(EXECUTE | READ_FILE | READ_DIR)
    fields = [writing]
    if version >= 4:
        fields.append(3)  # TCP bind and connect
    if version >= 6:
        fields.append(3)  # abstract sockets and signals
    rules = landlock(LANDLOCK_CREATE, struct.pack(f"{len(fields)}Q", *fields), ctypes.c_size_t(8 * len(fields)), 0)
    device = writing & (WRITE_FILE | TRUNCATE | IOCTL_DEV)
    for path, rights in ((folder, writing), ("/dev/null", device), ("/dev/zero", device)):
        place = os.open(path, os.O_PATH | os.O_CLOEXEC)
        landlock(LANDLOCK_ADD, rules, 1, struct.pack("=Qi", rights, place), 0)
    if libc.prctl(38, 1, 0, 0, 0):  # no new privileges, which both need
        stop("no_new_privs")
    landlock(LANDLOCK_RESTRICT, rules, 0)


def guard_calls() -> None:
    if platform.machine() not in MACHINES:
        sys.exit("confine: not on this kind of processor")
    arch, ioctl, refused, pretended = MACHINES[platform.machine()]

    def step(code: int, value: int, yes: int = 0, no: int = 0) -> bytes:
        return struct.pack("HBBI", code, yes, no, value)

    def when(number: int, answer: int) -> list:
        return [step(EQUALS, number, 0, 1), step(RETURN, answer)]

    steps = [step(LOAD, 4), step(EQUALS, arch, 1), step(RETURN, KILL), step(LOAD, 0)]
    if arch == MACHINES["x86_64"][0]:
        steps += [step(AT_LEAST, 0x40000000, 0, 1), step(RETURN, KILL)]  # the x32 numbers of the same calls
    for number in refused:
        steps += when(number, REFUSE)
    for number in pretended:
        steps += when(number, PRETEND)
    steps += [step(EQUALS, ioctl, 0, 5), step(LOAD, 24)] + when(TIOCSTI, REFUSE) + when(TIOCLINUX, REFUSE)
    steps.append(step(RETURN, ALLOW))
    program = ctypes.create_string_buffer(b"".join(steps))
    if libc.prctl(22, 2, struct.pack("HxxxxxxP", len(steps), ctypes.addressof(program)), 0, 0):
        stop("seccomp")


def main() -> None:
    folder, command = sys.argv[1], sys.argv[2:]
    os.closerange(3, os.sysconf("SC_OPEN_MAX"))
    guard_files(folder)
    guard_calls()
    for ignored in (signal.SIGPIPE, signal.SIGXFSZ):  # by Python, and that would hold for the command: `cat file | head` then complains of a broken pipe
        signal.signal(ignored, signal.SIG_DFL)
    os.execvp(command[0], command)


if __name__ == "__main__":
    main()
