import asyncio
import socket


def support_restricted_loop():
    """Bound selector sleeps if the sandbox blocks asyncio's thread wakeup socket."""
    try:
        a, b = socket.socketpair()
        with a, b:
            a.send(b"x")
    except PermissionError:
        loop = asyncio.get_running_loop()

        def tick():
            loop.call_later(0.05, tick)

        tick()
