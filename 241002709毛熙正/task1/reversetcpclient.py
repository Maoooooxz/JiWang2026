#!/usr/bin/env python3
"""TCP reverse client for the computer networking lab."""

from __future__ import annotations

import argparse
import logging
import random
import socket
import struct
from pathlib import Path


TYPE_INITIALIZATION = 1
TYPE_AGREE = 2
TYPE_REVERSE_REQUEST = 3
TYPE_REVERSE_ANSWER = 4

INIT_STRUCT = struct.Struct("!HI")
TYPE_STRUCT = struct.Struct("!H")
DATA_HEADER_STRUCT = struct.Struct("!HI")


def setup_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger("reverse-tcp-client")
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


def split_into_random_blocks(data: bytes, lmin: int, lmax: int, seed: int | None) -> list[bytes]:
    if lmin <= 0:
        raise ValueError("lmin must be positive")
    if lmax < lmin:
        raise ValueError("lmax must be greater than or equal to lmin")

    rng = random.Random(seed)
    blocks = []
    offset = 0
    while offset < len(data):
        remaining = len(data) - offset
        if remaining <= lmax:
            block_length = remaining
        else:
            block_length = rng.randint(lmin, min(lmax, remaining))
        blocks.append(data[offset : offset + block_length])
        offset += block_length
    return blocks


def send_initialization(sock: socket.socket, block_count: int) -> None:
    sock.sendall(INIT_STRUCT.pack(TYPE_INITIALIZATION, block_count))


def send_reverse_request(sock: socket.socket, payload: bytes) -> None:
    packet = DATA_HEADER_STRUCT.pack(TYPE_REVERSE_REQUEST, len(payload)) + payload
    sock.sendall(packet)


def receive_agree(sock: socket.socket) -> None:
    packet_type = TYPE_STRUCT.unpack(recv_exact(sock, TYPE_STRUCT.size))[0]
    if packet_type != TYPE_AGREE:
        raise ValueError(f"expected agree type=2, got type={packet_type}")


def receive_reverse_answer(sock: socket.socket) -> bytes:
    header = recv_exact(sock, DATA_HEADER_STRUCT.size)
    packet_type, length = DATA_HEADER_STRUCT.unpack(header)
    if packet_type != TYPE_REVERSE_ANSWER:
        raise ValueError(f"expected reverseAnswer type=4, got type={packet_type}")
    return recv_exact(sock, length)


def run_client(
    server_ip: str,
    server_port: int,
    input_file: Path,
    output_file: Path,
    lmin: int,
    lmax: int,
    seed: int | None,
    log_path: Path,
) -> None:
    logger = setup_logger(log_path)
    data = input_file.read_bytes()
    data.decode("ascii")
    blocks = split_into_random_blocks(data, lmin, lmax, seed)
    logger.info(
        "input file=%s bytes=%d lmin=%d lmax=%d seed=%s blocks=%d",
        input_file,
        len(data),
        lmin,
        lmax,
        seed,
        len(blocks),
    )

    reversed_blocks = []
    with socket.create_connection((server_ip, server_port), timeout=10) as sock:
        logger.info("connected server=%s:%d", server_ip, server_port)
        send_initialization(sock, len(blocks))
        logger.info("send type=Initialization N=%d", len(blocks))
        receive_agree(sock)
        logger.info("recv type=agree")

        for index, block in enumerate(blocks, start=1):
            send_reverse_request(sock, block)
            logger.info("send type=reverseRequest index=%d length=%d", index, len(block))
            answer = receive_reverse_answer(sock)
            logger.info("recv type=reverseAnswer index=%d length=%d", index, len(answer))
            reversed_blocks.append(answer)
            print(f"第 {index} 块: {answer.decode('ascii', errors='replace')}")

    final_data = b"".join(reversed(reversed_blocks))
    output_file.write_bytes(final_data)
    logger.info("wrote reversed output=%s bytes=%d", output_file, len(final_data))
    print(f"完整反转文件已写入: {output_file}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TCP reverse client")
    parser.add_argument("server_ip", help="server IP address")
    parser.add_argument("server_port", type=int, help="server TCP port")
    parser.add_argument("input_file", help="ASCII input text file")
    parser.add_argument("output_file", help="path for the full reversed output file")
    parser.add_argument("--lmin", type=int, default=50, help="minimum block size")
    parser.add_argument("--lmax", type=int, default=100, help="maximum block size")
    parser.add_argument("--seed", type=int, default=None, help="random seed for block sizes")
    parser.add_argument(
        "--log",
        default="run_log.txt",
        help="path of the runtime log file",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_client(
        args.server_ip,
        args.server_port,
        Path(args.input_file),
        Path(args.output_file),
        args.lmin,
        args.lmax,
        args.seed,
        Path(args.log),
    )


if __name__ == "__main__":
    main()
