import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import serial
import socket
import threading
import time
import sys

import subprocess
import re

#import ctypes  # 新增管理员权限检查
import traceback  # 新增错误跟踪

class VirtualPortManager:
    SETUPC_PATH =r'"C:\Program Files (x86)\com0com\setupc.exe"' 
    #INF_PATH = r"C:\Program Files (x86)\com0com\com0com.inf"
    @classmethod
    def execute_cmd(cls, command):
        """执行setupc命令并返回输出（改进错误处理）"""
        try:
            # 构建完整命令字符串（关键修改）
            full_cmd = f'{cls.SETUPC_PATH} {" ".join(command)}'
            
            result = subprocess.run(
                full_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=True,  # 必须启用shell解析路径
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True  # 捕获非零返回码
            )
            return result.stdout.strip(), result.stderr.strip()
        except subprocess.CalledProcessError as e:
            return e.stdout, f"Exit code {e.returncode}: {e.stderr}"
        except Exception as e:
            return "", f"Command execution failed: {str(e)}"

    @classmethod
    def get_port_pairs(cls):
        """获取当前虚拟串口对列表"""
        output, _ = cls.execute_cmd(["list"])
        ports = {}
        
        # 使用正则解析端口信息
        pattern = r"CNC([AB])(\d+)\s+(PortName=)?(COM\d+)"
        for line in output.split('\n'):
            match = re.search(pattern, line)
            if match:
                port_type, pair_id, _, com_name = match.groups()
                pair_id = int(pair_id)
                if pair_id not in ports:
                    ports[pair_id] = {'A': None, 'B': None}
                ports[pair_id][port_type] = com_name
                
        return [pair for pair in ports.values() if pair['A'] and pair['B']]
        
    @classmethod
    def create_pair(cls, port_a, port_b):
        """创建新的虚拟串口对"""
        cmd = [
            "install",
            #f"/inf={cls.INF_PATH}", 
            f"PortName={port_a}",
            f"PortName={port_b}"
            "--silent"  # 添加静默参数
        ]
        output, error = cls.execute_cmd(cmd)
        #return "completed successfully" in output, output + "\n" + error
        success = "completed successfully" in output
        return success, f"{output}\n{error}"
        

    @classmethod
    def delete_pair(cls, pair_id):
        """删除指定编号的端口对"""
        output, error = cls.execute_cmd(["remove", str(pair_id)])
        return "completed successfully" in output, output + "\n" + error


class SerialBridgeGUI:
    def __init__(self, master):
        self.master = master
        self.master.title("Serial-TCP Bridge v2.1")
        self.running = False
        self.ser = None
        self.tcp_sock = None
        
        # GUI布局
        self.create_widgets()
        
        # 协议指令模板（需根据实际协议修改）
        self.baudrate_cmd = "SET_BAUDRATE={}\r\n"  # 示例指令格式
        
        # 新增虚拟串口管理功能
        self.create_virtual_port_ui()
        self.refresh_port_pairs()
        

    def create_widgets(self):
        """创建界面元素"""
        # 控制面板
        control_frame = ttk.LabelFrame(self.master, text="连接控制")
        control_frame.grid(row=0, column=0, padx=10, pady=5, sticky="ew")
        #control_frame.grid_columnconfigure(0, weight=1)
        #control_frame.grid_columnconfigure(1, weight=1)

        # 串口参数
        ttk.Label(control_frame, text="虚拟串口:").grid(row=0, column=0, sticky="w")
        self.com_port = ttk.Combobox(control_frame, values=self.get_serial_ports())
        self.com_port.grid(row=0, column=1, sticky="ew")
        
        # 网络参数
        ttk.Label(control_frame, text="TCP IP:").grid(row=1, column=0, sticky="w")
        self.tcp_ip = ttk.Entry(control_frame)
        self.tcp_ip.insert(0, "192.168.100.102")
        self.tcp_ip.grid(row=1, column=1, sticky="ew")
        
        ttk.Label(control_frame, text="TCP Port:").grid(row=2, column=0, sticky="w")
        self.tcp_port = ttk.Entry(control_frame)
        self.tcp_port.insert(0, "8899")
        self.tcp_port.grid(row=2, column=1, sticky="ew")

        # 波特率控制
        ttk.Label(control_frame, text="目标波特率:").grid(row=3, column=0, sticky="w")
        self.baudrate_entry = ttk.Combobox(control_frame, 
                                         values=["9600", "115200", "230400", "460800","921600","1000000"])
        self.baudrate_entry.set("115200")
        self.baudrate_entry.grid(row=3, column=1, sticky="ew")
        
        # 控制按钮（放在同一行）
        self.btn_connect = ttk.Button(control_frame, text="连接", command=self.toggle_connection)
        self.btn_connect.grid(row=4, column=0, padx=5, pady=5, sticky="ew")
        
        btn_send_baud = ttk.Button(control_frame, text="发送波特率指令", command=self.send_baudrate_cmd)
        btn_send_baud.grid(row=4, column=1, padx=5, pady=5, sticky="ew")

        # 日志窗口
        log_frame = ttk.LabelFrame(self.master, text="通信日志")
        log_frame.grid(row=1, column=0, padx=10, pady=5, sticky="nsew")
        self.master.grid_rowconfigure(1, weight=1)
        
        self.log_area = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, width=60, height=15)
        self.log_area.pack(expand=True, fill="both")

    def get_serial_ports(self):
        """获取可用串口列表"""
        ports = ['COM{}'.format(i + 1) for i in range(256)]
        available_ports = []
        for port in ports:
            try:
                s = serial.Serial(port)
                s.close()
                available_ports.append(port)
            except (OSError, serial.SerialException):
                pass
        return available_ports

    def toggle_connection(self):
        """连接/断开控制"""
        if not self.running:
            self.connect_devices()
        else:
            self.disconnect_devices()

    def connect_devices(self):
        """初始化连接"""
        try:
            # 初始化串口
            self.ser = serial.Serial(
                port=self.com_port.get(),
                baudrate=int(self.baudrate_entry.get()),
                timeout=0.1
            )
            
            # 初始化TCP连接
            self.tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.tcp_sock.connect((self.tcp_ip.get(), int(self.tcp_port.get())))
            
            # 设置非阻塞模式
            if sys.platform == 'win32':
                self.tcp_sock.setblocking(False)
            else:
                self.tcp_sock.setblocking(0)

            self.running = True
            self.btn_connect.config(text="断开")
            self.log("连接成功建立")
            
            # 启动数据转发线程
            threading.Thread(target=self.uart_to_tcp, daemon=True).start()
            threading.Thread(target=self.tcp_to_uart, daemon=True).start()
            
        except Exception as e:
            self.log(f"连接失败: {str(e)}")
            self.disconnect_devices()

    def disconnect_devices(self):
        """断开连接"""
        self.running = False
        if self.ser:
            self.ser.close()
        if self.tcp_sock:
            self.tcp_sock.close()
        self.btn_connect.config(text="连接")
        self.log("连接已断开")

    def uart_to_tcp(self):
        """串口→TCP转发线程"""
        while self.running:
            try:
                if self.ser.in_waiting > 0:
                    data = self.ser.read(self.ser.in_waiting)
                    self.tcp_sock.sendall(data)
                    self.log(f"[UART→TCP] {data.hex()}", "send")
            except (BrokenPipeError, ConnectionResetError):
                self.log("TCP连接中断，尝试重连...")
                self.reconnect()
            time.sleep(0.01)

    def tcp_to_uart(self):
        """TCP→串口转发线程"""
        while self.running:
            try:
                data = self.tcp_sock.recv(1024)
                if data:
                    self.ser.write(data)
                    self.log(f"[TCP→UART] {data.hex()}", "receive")
            except BlockingIOError:
                pass  # 非阻塞模式正常
            except (ConnectionResetError, BrokenPipeError):
                self.log("TCP连接中断，尝试重连...")
                self.reconnect()
            time.sleep(0.01)

    def send_baudrate_cmd(self):
        """发送波特率更改指令"""
        if not self.running:
            self.log("请先建立连接")
            return
            
        new_baud = self.baudrate_entry.get()
        try:
            cmd = self.baudrate_cmd.format(new_baud).encode()
            self.tcp_sock.sendall(cmd)
            self.log(f"已发送波特率指令: {cmd.decode().strip()}")
            
            # 更新本地串口配置（需验证协议）
            self.ser.baudrate = int(new_baud)
            self.log(f"本地波特率已更新为: {new_baud}")
            
        except Exception as e:
            self.log(f"指令发送失败: {str(e)}")

    def reconnect(self):
        """重新连接"""
        self.disconnect_devices()
        time.sleep(3)
        self.connect_devices()

    def log(self, message, msg_type=None):
        """日志记录"""
        color_map = {
            "send": "blue",
            "receive": "green",
            None: "black"
        }
        self.log_area.configure(state="normal")
        self.log_area.insert(tk.END, f"{time.strftime('%H:%M:%S')} {message}\n", msg_type)
        self.log_area.tag_config("send", foreground="blue")
        self.log_area.tag_config("receive", foreground="green")
        self.log_area.see(tk.END)
        self.log_area.configure(state="disabled")
        
        
    def create_virtual_port_ui(self):
        """创建虚拟串口管理面板"""
        vcom_frame = ttk.LabelFrame(self.master, text="虚拟串口管理")
        vcom_frame.grid(row=2, column=0, padx=10, pady=5, sticky="ew")

        # 端口对列表
        self.tree = ttk.Treeview(vcom_frame, columns=("PairID", "PortA", "PortB"), show="headings", height=4)
        self.tree.heading("PairID", text="ID")
        self.tree.heading("PortA", text="端口A")
        self.tree.heading("PortB", text="端口B")
        self.tree.column("PairID", width=50, anchor="center")
        self.tree.column("PortA", width=100, anchor="center")
        self.tree.column("PortB", width=100, anchor="center")
        self.tree.grid(row=0, column=0, columnspan=3, padx=5, pady=5, sticky="ew")

        # 控制按钮
        ttk.Button(vcom_frame, text="刷新列表", command=self.refresh_port_pairs).grid(row=1, column=0, padx=2)
        ttk.Button(vcom_frame, text="删除选中", command=self.delete_selected_pair).grid(row=1, column=1, padx=2)
        
        # 创建新端口对
        input_frame = ttk.Frame(vcom_frame)
        input_frame.grid(row=2, column=0, columnspan=3, pady=5, sticky="ew")
        
        ttk.Label(input_frame, text="端口A:").pack(side=tk.LEFT)
        self.new_port_a = ttk.Entry(input_frame, width=8)
        self.new_port_a.pack(side=tk.LEFT, padx=2)
        
        ttk.Label(input_frame, text="端口B:").pack(side=tk.LEFT)
        self.new_port_b = ttk.Entry(input_frame, width=8)
        self.new_port_b.pack(side=tk.LEFT, padx=2)
        
        ttk.Button(input_frame, text="创建新端口对", command=self.create_port_pair).pack(side=tk.LEFT, padx=5)

    def refresh_port_pairs(self):
        """刷新虚拟串口列表"""
        self.tree.delete(*self.tree.get_children())
        try:
            port_pairs = VirtualPortManager.get_port_pairs()
            for idx, pair in enumerate(port_pairs):
                self.tree.insert("", "end", values=(idx, pair["A"], pair["B"]))
        except Exception as e:
            self.log(f"刷新端口列表失败: {str(e)}")

    def create_port_pair(self):
        """创建新端口对"""
        #port_a = self.new_port_a.get().strip()
        #port_b = self.new_port_b.get().strip()
        port_a = self.new_port_a.get().strip().upper()
        port_b = self.new_port_b.get().strip().upper()
        
        '''if not port_a.startswith("COM") or not port_b.startswith("COM"):
            messagebox.showerror("错误", "端口名称必须符合COM格式（如COM12）")
            return'''
        # 增强输入验证（正则表达式校验）
        if not re.match(r"^COM\d+$", port_a) or not re.match(r"^COM\d+$", port_b):
            messagebox.showerror("错误", "端口格式应为COM+数字（如COM12）")
            return
            
        # 防止重复创建（新增检查）
        existing_ports = [p for pair in VirtualPortManager.get_port_pairs() for p in pair.values()]
        if port_a in existing_ports or port_b in existing_ports:
            messagebox.showerror("错误", "端口已被占用")
            return
            
        def execute_create():
            success, msg = VirtualPortManager.create_pair(port_a, port_b)
            self.log(f"创建端口对操作结果：\n{msg}")
            if success:
                self.refresh_port_pairs()
                self.master.after(0, lambda: self.com_port.config(values=self.get_serial_ports()))
                
        threading.Thread(target=execute_create, daemon=True).start()

    def delete_selected_pair(self):
        """删除选中的端口对"""
        selected = self.tree.selection()
        if not selected:
            return
            
        pair_id = self.tree.item(selected[0], "values")[0]
        
        def execute_delete():
            success, msg = VirtualPortManager.delete_pair(pair_id)
            self.log(f"删除端口对操作结果：\n{msg}")
            if success:
                self.refresh_port_pairs()
                self.master.after(0, lambda: self.com_port.config(values=self.get_serial_ports()))
                
        threading.Thread(target=execute_delete, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("450x700")
    root.resizable(False, False)  # 禁用窗口调整
    app = SerialBridgeGUI(root)
    root.mainloop()