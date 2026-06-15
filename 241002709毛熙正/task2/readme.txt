Task2 UDP Socket Programming
============================

运行环境
--------
Python 3.8+。网络和协议逻辑仅使用标准库 socket、struct、argparse、logging。
RTT 统计优先使用 pandas；若验收环境没有 pandas，则自动退回标准库 statistics。

文件说明
--------
udpserver.py：UDP 服务端，完成应用层握手、StudentID 字段校验、模拟丢包、累计 ACK。
udpclient.py：UDP 客户端，完成握手、固定发送窗口、超时重传、RTT 统计。
input_ascii.txt：可选测试输入文件。
run_log.txt：程序运行时自动生成，记录发包、收包、超时、重传和汇总数据。
udp_packet_capture.doc：说明文档模板，含抓包、关键实现点、知识点、git URL。

协议格式
--------
所有整数均使用网络字节序。报文头固定 9 bytes：
Type(1 byte) + StudentID(2 bytes) + Seq(2 bytes) + Ack(2 bytes) + Length(2 bytes) + Payload。

Type 取值：
1 HELLO，2 HELLO_ACK，3 DATA，4 ACK，5 FIN，6 FIN_ACK。

StudentID 字段：
客户端取学号后 4 位，与 0x5A3C 做 XOR 后填入 StudentID 字段。
服务端收到 HELLO 后，将该字段再 XOR 0x5A3C，若结果在 0-9999 范围内，则认为连接请求合法。
本提交使用学号 241002709，后四位为 2709，协议中的 StudentID 字段值为 2709 XOR 0x5A3C = 0x50A9。

启动命令
--------
先启动服务端：
python udpserver.py --host 0.0.0.0 --port 9002 --loss-rate 0.2 --seed 7

再启动客户端，默认生成 30 个 UDP 数据包：
python udpclient.py 127.0.0.1 9002 --student-id 241002709 --timeout-ms 300 --seed 42

也可以发送指定文件：
python udpclient.py 127.0.0.1 9002 --student-id 241002709 --input-file input_ascii.txt --timeout-ms 300 --seed 42

参数说明
--------
--loss-rate：服务端模拟 client->server DATA 丢包概率。
--student-id：客户端学号，验收前替换为真实学号。
--timeout-ms：客户端超时时间，默认 300ms。
--window-bytes：固定发送窗口大小，默认 400 bytes。
--packets：无输入文件时生成的数据包数量，默认 30。
--payload-min/--payload-max：每个 UDP DATA payload 的随机长度范围，默认 40-80 bytes。
--seed：随机种子，用于复现分包与丢包过程。
--log：运行日志路径，默认 run_log.txt。

实现说明
--------
程序在 UDP 之上实现简化可靠传输。client 先发送 HELLO 完成应用层连接建立；连接建立后进入数据传输阶段。
client 使用简化 GBN 协议：窗口固定 400 bytes，可连续发送窗口内多个 DATA；server 只按期望序号接收，返回累计 ACK。
若 client 在超时时间内没有收到 ACK，则从 base 序号开始重传当前窗口内未确认的数据包。
server 只模拟 client 到 server 方向 DATA 包丢失，丢弃时不返回 ACK；server 到 client 方向假定可靠。
client 收到 ACK 后计算 RTT，并在所有数据发送完成后输出丢包/重传统计和 RTT 最大值、最小值、平均值、标准差。

验收建议
--------
1. 用 Wireshark 过滤 udp.port == 9002，截图显示 HELLO、HELLO_ACK、DATA、ACK、FIN、FIN_ACK。
2. 对照 run_log.txt 中的时间戳和 Wireshark 抓包时间。
3. 将 --loss-rate 设为 0.0，确认无重传也能完成传输。
4. 将 --loss-rate 设为 0.2 或 0.3，确认会出现超时和重传。
5. 说明 StudentID 字段校验、GBN 窗口、累计 ACK、RTT 统计的实现方式。
