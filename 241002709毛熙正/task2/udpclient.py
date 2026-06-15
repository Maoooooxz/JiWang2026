#!/usr/bin/env python3
"""UDP reliable-transfer client with a simplified GBN sender."""

from __future__ import annotations

import argparse
import logging
import random
import socket
import statistics
import struct
import time
from pathlib import Path


TYPE_HELLO = 1
TYPE_HELLO_ACK = 2
TYPE_DATA = 3
TYPE_ACK = 4
TYPE_FIN = 5
TYPE_FIN_ACK = 6

STUDENT_XOR_MASK = 0x5A3C
PACKET_STRUCT = struct.Struct("!BHHHH")


def setup_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger("udp-client")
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


def pack_packet(packet_type: int, student_field: int, seq: int = 0, ack: int = 0, payload: bytes = b"") -> bytes:
    if len(payload) > 65535:
        raise ValueError("payload too large")
    return PACKET_STRUCT.pack(packet_type, student_field, seq, ack, len(payload)) + payload


def unpack_packet(raw: bytes) -> tuple[int, int, int, int, bytes]:
    if len(raw) < PACKET_STRUCT.size:
        raise ValueError("packet shorter than UDP lab header")
    packet_type, student_field, seq, ack, length = PACKET_STRUCT.unpack(raw[: PACKET_STRUCT.size])
    payload = raw[PACKET_STRUCT.size :]
    if len(payload) != length:
        raise ValueError(f"payload length mismatch: header={length}, actual={len(payload)}")
    return packet_type, student_field, seq, ack, payload


def build_student_field(student_id: str) -> int:
    digits = "".join(ch for ch in student_id if ch.isdigit())
    if len(digits) < 4:
        raise ValueError("student id must contain at least four digits")
    suffix = int(digits[-4:])
    if not 0 <= suffix <= 9999:
        raise ValueError("student id suffix must be a four-digit integer")
    return suffix ^ STUDENT_XOR_MASK


def generate_payloads(packet_count: int, payload_min: int, payload_max: int, seed: int | None) -> list[bytes]:
    if packet_count <= 0:
        raise ValueError("packet_count must be positive")
    if payload_min <= 0 or payload_max < payload_min:
        raise ValueError("invalid payload size range")

    rng = random.Random(seed)
    payloads = []
    for index in range(packet_count):
        size = rng.randint(payload_min, payload_max)
        text = (f"packet-{index:03d}-" * ((size // 11) + 2)).encode("ascii")
        payloads.append(text[:size])
    return payloads


def split_file_payloads(input_file: Path, payload_min: int, payload_max: int, seed: int | None) -> list[bytes]:
    data = input_file.read_bytes()
    rng = random.Random(seed)
    payloads = []
    offset = 0
    while offset < len(data):
        remaining = len(data) - offset
        length = remaining if remaining <= payload_max else rng.randint(payload_min, min(payload_max, remaining))
        payloads.append(data[offset : offset + length])
        offset += length
    return payloads


def byte_ranges(payloads: list[bytes]) -> list[tuple[int, int]]:
    ranges = []
    offset = 1
    for payload in payloads:
        start = offset
        end = offset + len(payload) - 1
        ranges.append((start, end))
        offset = end + 1
    return ranges


def summarize_rtt(rtts_ms: list[float]) -> tuple[float, float, float, float, str]:
    if not rtts_ms:
        return 0.0, 0.0, 0.0, 0.0, "none"
    try:
        import pandas as pd

        series = pd.Series(rtts_ms, dtype="float64")
        return (
            float(series.max()),
            float(series.min()),
            float(series.mean()),
            float(series.std(ddof=0)),
            "pandas",
        )
    except Exception:
        max_rtt = max(rtts_ms)
        min_rtt = min(rtts_ms)
        avg_rtt = statistics.mean(rtts_ms)
        std_rtt = statistics.pstdev(rtts_ms) if len(rtts_ms) > 1 else 0.0
        return max_rtt, min_rtt, avg_rtt, std_rtt, "statistics"


def send_packet(
    sock: socket.socket,
    server: tuple[str, int],
    student_field: int,
    seq: int,
    payload: bytes,
    packets: list[dict[str, object]],
    ranges: list[tuple[int, int]],
    logger: logging.Logger,
    retransmit: bool = False,
) -> None:
    sock.sendto(pack_packet(TYPE_DATA, student_field, seq=seq, payload=payload), server)
    now = time.perf_counter()
    packets[seq]["last_sent"] = now
    packets[seq]["send_count"] = int(packets[seq]["send_count"]) + 1
    start, end = ranges[seq]
    if retransmit:
        print(f"重传第 {seq + 1} 个（第 {start}-{end} 字节）数据包")
        logger.info("retransmit DATA seq=%d bytes=%d-%d length=%d", seq, start, end, len(payload))
    else:
        print(f"第 {seq + 1} 个（第 {start}-{end} 字节）client 端已经发送")
        logger.info("send DATA seq=%d bytes=%d-%d length=%d", seq, start, end, len(payload))


def run_handshake(
    sock: socket.socket,
    server: tuple[str, int],
    student_field: int,
    timeout_seconds: float,
    max_retries: int,
    logger: logging.Logger,
) -> None:
    for attempt in range(1, max_retries + 1):
        sock.sendto(pack_packet(TYPE_HELLO, student_field), server)
        logger.info("send HELLO attempt=%d student_field=0x%04x", attempt, student_field)
        try:
            raw, _ = sock.recvfrom(65535)
            packet_type, response_student, _seq, ack, _payload = unpack_packet(raw)
        except socket.timeout:
            logger.info("HELLO timeout attempt=%d", attempt)
            continue
        if packet_type == TYPE_HELLO_ACK and response_student == student_field and ack == 0:
            logger.info("recv HELLO_ACK")
            print("连接建立完成，进入数据传输阶段")
            return
    raise TimeoutError("failed to establish UDP application-layer connection")


def run_client(
    server_ip: str,
    server_port: int,
    student_id: str,
    timeout_ms: int,
    window_bytes: int,
    payloads: list[bytes],
    log_path: Path,
) -> None:
    logger = setup_logger(log_path)
    student_field = build_student_field(student_id)
    server = (server_ip, server_port)
    ranges = byte_ranges(payloads)
    packets = [
        {"payload": payload, "last_sent": None, "send_count": 0, "acked": False}
        for payload in payloads
    ]
    timeout_seconds = timeout_ms / 1000
    rtts_ms: list[float] = []
    base = 0
    next_seq = 0

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout_seconds)
        run_handshake(sock, server, student_field, timeout_seconds, max_retries=10, logger=logger)
        sock.settimeout(0.05)

        while base < len(packets):
            outstanding_bytes = sum(len(packets[index]["payload"]) for index in range(base, next_seq))
            while next_seq < len(packets):
                payload = packets[next_seq]["payload"]
                assert isinstance(payload, bytes)
                if outstanding_bytes + len(payload) > window_bytes:
                    break
                send_packet(sock, server, student_field, next_seq, payload, packets, ranges, logger)
                outstanding_bytes += len(payload)
                next_seq += 1

            try:
                raw, _ = sock.recvfrom(65535)
                packet_type, response_student, _seq, ack, _payload = unpack_packet(raw)
            except socket.timeout:
                packet = packets[base]
                last_sent = packet["last_sent"]
                if last_sent is not None and time.perf_counter() - float(last_sent) >= timeout_seconds:
                    logger.info("timeout base_seq=%d; retransmit window [%d,%d)", base, base, next_seq)
                    for seq in range(base, next_seq):
                        payload = packets[seq]["payload"]
                        assert isinstance(payload, bytes)
                        send_packet(sock, server, student_field, seq, payload, packets, ranges, logger, retransmit=True)
                continue

            if response_student != student_field or packet_type != TYPE_ACK:
                logger.info("ignore non-ACK packet type=%d ack=%d", packet_type, ack)
                continue
            if ack <= base:
                logger.info("recv duplicate ACK ack=%d base=%d", ack, base)
                continue
            if ack > len(packets):
                logger.warning("ignore impossible ACK ack=%d packet_count=%d", ack, len(packets))
                continue

            now = time.perf_counter()
            for seq in range(base, ack):
                if packets[seq]["acked"]:
                    continue
                packets[seq]["acked"] = True
                last_sent = packets[seq]["last_sent"]
                if last_sent is not None:
                    rtt = (now - float(last_sent)) * 1000
                    rtts_ms.append(rtt)
                    start, end = ranges[seq]
                    print(f"第 {seq + 1} 个（第 {start}-{end} 字节）server 端已经收到，RTT 是 {rtt:.2f} ms")
                    logger.info("recv ACK seq=%d ack=%d RTT=%.2fms", seq, ack, rtt)
            base = ack

        sock.settimeout(timeout_seconds)
        for attempt in range(1, 6):
            sock.sendto(pack_packet(TYPE_FIN, student_field, ack=len(packets)), server)
            logger.info("send FIN attempt=%d", attempt)
            try:
                raw, _ = sock.recvfrom(65535)
                packet_type, response_student, _seq, ack, _payload = unpack_packet(raw)
            except socket.timeout:
                continue
            if packet_type == TYPE_FIN_ACK and response_student == student_field:
                logger.info("recv FIN_ACK ack=%d", ack)
                break

    total_sends = sum(int(packet["send_count"]) for packet in packets)
    retransmissions = total_sends - len(packets)
    loss_rate = (retransmissions / total_sends * 100) if total_sends else 0.0
    max_rtt, min_rtt, avg_rtt, std_rtt, stats_backend = summarize_rtt(rtts_ms)

    print("【汇总】")
    print(f"原始数据包数量: {len(packets)}")
    print(f"实际发送 UDP packet number: {total_sends}")
    print(f"重传次数: {retransmissions}")
    print(f"估计丢包率: {loss_rate:.2f}%")
    print(f"最大 RTT: {max_rtt:.2f} ms")
    print(f"最小 RTT: {min_rtt:.2f} ms")
    print(f"平均 RTT: {avg_rtt:.2f} ms")
    print(f"RTT 标准差: {std_rtt:.2f} ms")
    print(f"统计后端: {stats_backend}")
    logger.info(
        "summary packets=%d total_sends=%d retransmissions=%d loss_rate=%.2f max_rtt=%.2f min_rtt=%.2f avg_rtt=%.2f std_rtt=%.2f stats_backend=%s",
        len(packets),
        total_sends,
        retransmissions,
        loss_rate,
        max_rtt,
        min_rtt,
        avg_rtt,
        std_rtt,
        stats_backend,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="UDP reliable-transfer client")
    parser.add_argument("server_ip", help="server IP address")
    parser.add_argument("server_port", type=int, help="server UDP port")
    parser.add_argument("--student-id", default="241002709", help="student id; last four digits are XORed with 0x5A3C")
    parser.add_argument("--timeout-ms", type=int, default=300, help="timeout before retransmission")
    parser.add_argument("--window-bytes", type=int, default=400, help="fixed sender window size in bytes")
    parser.add_argument("--packets", type=int, default=30, help="generated packet count when no input file is provided")
    parser.add_argument("--payload-min", type=int, default=40, help="minimum UDP payload size")
    parser.add_argument("--payload-max", type=int, default=80, help="maximum UDP payload size")
    parser.add_argument("--seed", type=int, default=None, help="random seed for generated data")
    parser.add_argument("--input-file", default=None, help="optional file to transmit instead of generated packets")
    parser.add_argument("--log", default="run_log.txt", help="path of the runtime log file")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.input_file:
        payloads = split_file_payloads(Path(args.input_file), args.payload_min, args.payload_max, args.seed)
    else:
        payloads = generate_payloads(args.packets, args.payload_min, args.payload_max, args.seed)
    run_client(
        args.server_ip,
        args.server_port,
        args.student_id,
        args.timeout_ms,
        args.window_bytes,
        payloads,
        Path(args.log),
    )


if __name__ == "__main__":
    main()
