#!/usr/bin/env python3
"""TCP reverse server for the computer networking lab."""

from __future__ import annotations

import argparse
import logging
import socket
import struct
import threading
from pathlib import Path


TYPE_INITIALIZATION = 1
TYPE_AGREE = 2
TYPE_REVERSE_REQUEST = 3
TYPE_REVERSE_ANSWER = 4

INIT_STRUCT = struct.Struct("!HI")
TYPE_STRUCT = struct.Struct("!H")
DATA_HEADER_STRUCT = struct.Struct("!HI")
MAX_BLOCK_SIZE = 1024 * 1024


def setup_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger("reverse-tcp-server")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s.%(msecs)03d %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    return logger


def recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        data = sock.recv(remaining)
        if not data:
            raise ConnectionError("connection closed before enough bytes were received")
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


def send_agree(sock: socket.socket) -> None:
    sock.sendall(TYPE_STRUCT.pack(TYPE_AGREE))


def send_reverse_answer(sock: socket.socket, payload: bytes) -> None:
    packet = DATA_HEADER_STRUCT.pack(TYPE_REVERSE_ANSWER, len(payload)) + payload
    sock.sendall(packet)


def handle_client(conn: socket.socket, address: tuple[str, int], logger: logging.Logger) -> None:
    peer = f"{address[0]}:{address[1]}"
    logger.info("accepted client=%s", peer)
    try:
        packet = recv_exact(conn, INIT_STRUCT.size)
        packet_type, block_count = INIT_STRUCT.unpack(packet)
        if packet_type != TYPE_INITIALIZATION:
            raise ValueError(f"expected Initialization type=1, got type={packet_type}")

        logger.info("recv client=%s type=Initialization N=%d", peer, block_count)
        send_agree(conn)
        logger.info("send client=%s type=agree", peer)

        for index in range(1, block_count + 1):
            header = recv_exact(conn, DATA_HEADER_STRUCT.size)
            packet_type, length = DATA_HEADER_STRUCT.unpack(header)
            if packet_type != TYPE_REVERSE_REQUEST:
                raise ValueError(f"expected reverseRequest type=3, got type={packet_type}")
            if length > MAX_BLOCK_SIZE:
                raise ValueError(f"reverseRequest block is too large: {length} bytes")

            payload = recv_exact(conn, length)
            logger.info(
                "recv client=%s type=reverseRequest index=%d length=%d",
                peer,
                index,
                length,
            )
            reversed_payload = payload[::-1]
            send_reverse_answer(conn, reversed_payload)
            logger.info(
                "send client=%s type=reverseAnswer index=%d length=%d",
                peer,
                index,
                len(reversed_payload),
            )
    except Exception as exc:
        logger.exception("client=%s failed: %s", peer, exc)
    finally:
        conn.close()
        logger.info("closed client=%s", peer)


def run_server(host: str, port: int, log_path: Path) -> None:
    logger = setup_logger(log_path)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((host, port))
        server.listen()
        logger.info("server listening host=%s port=%d", host, port)
        print(f"TCP reverse server listening on {host}:{port}")

        while True:
            conn, address = server.accept()
            thread = threading.Thread(
                target=handle_client,
                args=(conn, address, logger),
                daemon=True,
            )
            thread.start()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TCP reverse server")
    parser.add_argument("--host", default="0.0.0.0", help="IP address to bind")
    parser.add_argument("--port", type=int, default=9001, help="TCP port to bind")
    parser.add_argument(
        "--log",
        default="run_log.txt",
        help="path of the runtime log file",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_server(args.host, args.port, Path(args.log))


if __name__ == "__main__":
    main()
