Task1 TCP Socket Programming
============================

运行环境
--------
Python 3.8+，仅使用标准库 socket、threading、struct、argparse、logging。

文件说明
--------
reversetcpserver.py：TCP 服务端，负责接收 reverseRequest 并返回 reverseAnswer。
reversetcpclient.py：TCP 客户端，读取 ASCII 文件、随机分块、发送请求、保存完整反转文件。
input_ascii.txt：测试用 ASCII 输入文件。
run_log.txt：程序运行时自动生成，记录每次报文发送和接收时间。
tcp_packet_capture.doc：说明文档模板，含抓包、关键实现点、知识点、git URL。

协议格式
--------
所有整数均使用网络字节序（big endian）。
Initialization：Type(2 bytes)=1 + N(4 bytes)，N 为分块数量。
agree：Type(2 bytes)=2。
reverseRequest：Type(2 bytes)=3 + Length(4 bytes) + Data。
reverseAnswer：Type(2 bytes)=4 + Length(4 bytes) + reverseData。

启动命令
--------
先启动服务端：
python reversetcpserver.py --host 0.0.0.0 --port 9001

再启动客户端：
python reversetcpclient.py 127.0.0.1 9001 input_ascii.txt output_reversed.txt --lmin 50 --lmax 100 --seed 42

参数说明
--------
server_ip/server_port：服务端 IP 和端口。
input_file：待反转的 ASCII 文本。
output_file：最终完整反转结果文件。
--lmin/--lmax：随机分块长度范围，最后一块可小于 lmin。
--seed：随机种子，验收时可复现分块。
--log：运行日志路径，默认 run_log.txt。

实现说明
--------
客户端先读取完整文件并按 [Lmin, Lmax] 随机分块，再发送 Initialization 告诉服务端块数 N。
每块数据通过 reverseRequest 发送给服务端；服务端把该块 bytes 反转后通过 reverseAnswer 返回。
客户端逐块打印返回内容，并按“最后一块返回值在最前”的顺序拼接，从而得到原文件的完整反转。
服务端使用 thread per connection 模型，可同时处理 2 个及以上 client。

验收建议
--------
1. 开两个终端同时运行两个 client，确认 server 能并发处理。
2. 用 Wireshark 过滤 tcp.port == 9001，截图显示四类报文。
3. 对照 run_log.txt 中的时间戳和 Wireshark 中报文时间。
4. 检查 output_reversed.txt 是否等于 input_ascii.txt 的完整反转。
