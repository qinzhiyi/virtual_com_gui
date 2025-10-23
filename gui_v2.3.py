import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog
import serial
import serial.tools.list_ports
import socket
import threading
import time
import sys
import subprocess
import re
import os

class VirtualCOMPortManager(tk.Toplevel):
    def __init__(self, master, setupc_path):
        super().__init__(master)
        self.setupc = setupc_path
        self.title("虚拟串口管理")
        self.geometry("600x400")
        self.resizable(False, False)
        
        self.port_pairs = {}
        self.create_widgets()
        self.refresh_list()
        self.protocol("WM_DELETE_WINDOW", self.dismiss)

    def dismiss(self):
        self.grab_release()
        self.destroy()

    def create_widgets(self):
        main_frame = ttk.Frame(self)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        list_frame = ttk.LabelFrame(main_frame, text="现有虚拟串口对")
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.tree = ttk.Treeview(list_frame, columns=("pair", "portA", "portB"), show="headings", height=6)
        self.tree.heading("pair", text="端口对ID")
        self.tree.heading("portA", text="COM A")
        self.tree.heading("portB", text="COM B")
        self.tree.pack(fill=tk.BOTH, expand=True)

        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(pady=5)

        ttk.Button(btn_frame, text="刷新列表", command=self.refresh_list).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="删除选中", command=self.delete_pair).pack(side=tk.LEFT, padx=5)

        create_frame = ttk.LabelFrame(main_frame, text="创建新端口对")
        create_frame.pack(fill=tk.X, pady=5)

        ttk.Label(create_frame, text="COM端口A:").grid(row=0, column=0, padx=5)
        self.new_comA = ttk.Entry(create_frame, width=8)
        self.new_comA.grid(row=0, column=1, padx=5)

        ttk.Label(create_frame, text="COM端口B:").grid(row=0, column=2, padx=5)
        self.new_comB = ttk.Entry(create_frame, width=8)
        self.new_comB.grid(row=0, column=3, padx=5)

        ttk.Button(create_frame, text="创建", command=self.create_pair).grid(row=0, column=4, padx=5)

    def run_command(self, cmd):
        try:
            result = subprocess.run(
                [self.setupc] + cmd,
                capture_output=True,
                text=True,
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            return result.stdout
        except subprocess.CalledProcessError as e:
            self.master.after(0, messagebox.showerror, "命令执行错误", f"错误信息：{e.stderr}")
            return ""

    def parse_port_pairs(self, output):
        pattern = r"CNC(A|B)(\d+)\s+PortName=COM(\d+)"
        ports = {}
        
        for line in output.splitlines():
            if match := re.search(pattern, line):
                pair_id = int(match.group(2))
                com_port = f"COM{match.group(3)}"
                
                if match.group(1) == "A":
                    ports.setdefault(pair_id, {})["A"] = com_port
                else:
                    ports.setdefault(pair_id, {})["B"] = com_port
        
        return [(f"Pair {k}", v['A'], v['B']) for k, v in ports.items() if 'A' in v and 'B' in v]

    def refresh_list(self):
        def update_tree(pairs):
            self.tree.delete(*self.tree.get_children())
            for pair in pairs:
                self.tree.insert("", tk.END, values=pair)
        
        threading.Thread(target=lambda: (
            self.after(0, update_tree, self.parse_port_pairs(self.run_command(["list"])))
        ), daemon=True).start()

    def create_pair(self):
        comA = self.new_comA.get().strip().upper()
        comB = self.new_comB.get().strip().upper()
        
        if not re.match(r"^COM\d+$", comA) or not re.match(r"^COM\d+$", comB):
            messagebox.showerror("输入错误", "请输入有效的COM端口号（如COM3）")
            return
        
        existing_ports = [port for pair in self.tree.get_children() 
                         for port in self.tree.item(pair)['values'][1:]]
        if comA in existing_ports or comB in existing_ports:
            messagebox.showerror("错误", "端口已被占用，请选择其他端口")
            return

        def create_thread():
            self.run_command(["install", f"PortName={comA}", f"PortName={comB}"])
            self.refresh_list()
            self.after(0, self.new_comA.delete, 0, tk.END)
            self.after(0, self.new_comB.delete, 0, tk.END)
            self.after(0, lambda: messagebox.showinfo("操作完成", "端口对创建成功"))
        
        threading.Thread(target=create_thread, daemon=True).start()

    def delete_pair(self):
        selected = self.tree.selection()
        if not selected:
            return
        
        pair_id = self.tree.item(selected[0], "values")[0].split()[-1]
        
        def delete_thread():
            self.run_command(["remove", pair_id])
            self.refresh_list()
            self.after(0, lambda: messagebox.showinfo("操作完成", "端口对删除成功"))
        
        threading.Thread(target=delete_thread, daemon=True).start()


class SerialBridgeGUI:
    def __init__(self, master):
        self.master = master
        self.master.title("Serial-TCP Bridge v2.3@琴之翼")
        self.master.resizable(False, False)
        self.running = False
        self.ser = None
        self.tcp_sock = None
        self.forward_threads = []
        
        self.create_widgets()
        self.baudrate_cmd = "SET_BAUDRATE={}\r\n"
        self.vcom_manager = None

    def create_widgets(self):
        control_frame = ttk.LabelFrame(self.master, text="连接控制")
        control_frame.grid(row=0, column=0, padx=10, pady=5, sticky="ew")

        ttk.Label(control_frame, text="连接串口:").grid(row=0, column=0, sticky="e")
        self.com_port = ttk.Combobox(control_frame, width=12)
        self.com_port.grid(row=0, column=1, padx=2, pady=2)
        ttk.Button(control_frame, text="刷新", command=self.update_ports).grid(row=0, column=2)
        
        ttk.Label(control_frame, text="TCP IP:").grid(row=1, column=0, sticky="e")
        self.tcp_ip = ttk.Entry(control_frame)
        self.tcp_ip.insert(0, "192.168.0.1")
        self.tcp_ip.grid(row=1, column=1, columnspan=2, sticky="ew")
        
        ttk.Label(control_frame, text="TCP Port:").grid(row=2, column=0, sticky="e")
        vcmd = (self.master.register(self.validate_port), '%P')
        self.tcp_port = ttk.Entry(control_frame, validate="key", validatecommand=vcmd)
        self.tcp_port.insert(0, "8899")
        self.tcp_port.grid(row=2, column=1, columnspan=2, sticky="ew")

        ttk.Label(control_frame, text="目标波特率:").grid(row=3, column=0, sticky="e")
        self.baudrate_entry = ttk.Combobox(control_frame, 
                                         values=["9600", "115200", "230400", "460800","921600","1000000"],
                                         width=10)
        self.baudrate_entry.set("115200")
        self.baudrate_entry.grid(row=3, column=1, padx=2, pady=2)

        btn_frame = ttk.Frame(control_frame)
        btn_frame.grid(row=4, column=0, columnspan=3, pady=5, sticky="ew")
        
        self.btn_connect = ttk.Button(btn_frame, text="连接", command=self.toggle_connection)
        self.btn_connect.pack(side=tk.LEFT, padx=2, expand=True)
        self.btn_send = ttk.Button(btn_frame, text="发送波特率", command=self.send_baudrate_cmd)
        self.btn_send.pack(side=tk.LEFT, padx=2, expand=True)
        ttk.Button(btn_frame, text="管理虚拟串口", command=self.show_virtual_com_manager).pack(side=tk.LEFT, padx=2, expand=True)

        log_frame = ttk.LabelFrame(self.master, text="通信日志")
        log_frame.grid(row=1, column=0, padx=10, pady=5, sticky="nsew")
        
        self.log_area = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, width=60, height=15)
        self.log_area.pack(expand=True, fill="both")
        self.log_area.tag_config("send", foreground="blue")
        self.log_area.tag_config("receive", foreground="green")
        self.log_area.configure(state="disabled")
        
        self.update_ports()

    def validate_port(self, value):
        return value.isdigit() or value == ""

    def update_ports(self):
        ports = [port.device for port in serial.tools.list_ports.comports()]
        self.com_port['values'] = ports
        if ports:
            self.com_port.current(0)

    def find_setupc(self):
        setupc_paths = [
            r"C:\Program Files (x86)\com0com\setupc.exe",
            r"C:\Program Files\com0com\setupc.exe"
        ]
        for path in setupc_paths:
            if os.path.isfile(path):
                return path
        return None

    def show_virtual_com_manager(self):
        setupc_exe = self.find_setupc()
        if not setupc_exe:
            answer = messagebox.askyesno("路径未找到", "未找到setupc.exe，是否手动选择？")
            if not answer:
                return
            setupc_exe = filedialog.askopenfilename(
                title="选择setupc.exe",
                filetypes=[("Executable", "setupc.exe")]
            )
            if not setupc_exe:
                return
        
        try:
            if self.vcom_manager and self.vcom_manager.winfo_exists():
                self.vcom_manager.lift()
                return
            self.vcom_manager = VirtualCOMPortManager(self.master, setupc_exe)
            self.vcom_manager.protocol("WM_DELETE_WINDOW", self.vcom_manager.dismiss)
        except Exception as e:
            messagebox.showerror("错误", f"无法启动管理工具：{str(e)}")

    def toggle_connection(self):
        if not self.running:
            self.connect_devices()
        else:
            self.disconnect_devices()

    def connect_devices(self):
        try:
            self.ser = serial.Serial(
                port=self.com_port.get(),
                baudrate=int(self.baudrate_entry.get()),
                timeout=0.1
            )
            
            self.tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.tcp_sock.settimeout(5)
            self.tcp_sock.connect((self.tcp_ip.get(), int(self.tcp_port.get())))
            
            if sys.platform == 'win32':
                self.tcp_sock.setblocking(False)
            else:
                self.tcp_sock.setblocking(0)

            self.running = True
            self.btn_connect.config(text="断开")
            self.log("连接成功建立")
            
            self.forward_threads = [
                threading.Thread(target=self.uart_to_tcp, daemon=True),
                threading.Thread(target=self.tcp_to_uart, daemon=True)
            ]
            for t in self.forward_threads:
                t.start()
            
        except Exception as e:
            self.log(f"连接失败: {str(e)}")
            self.disconnect_devices()

    def disconnect_devices(self):
        self.running = False
        try:
            if self.ser:
                self.ser.close()
        except Exception as e:
            self.log(f"关闭串口错误: {str(e)}")
        finally:
            self.ser = None
        
        try:
            if self.tcp_sock:
                self.tcp_sock.close()
        except Exception as e:
            self.log(f"关闭Socket错误: {str(e)}")
        finally:
            self.tcp_sock = None
        
        self.btn_connect.config(text="连接")
        self.log("连接已断开")

    def uart_to_tcp(self):
        while self.running and self.ser and self.tcp_sock:
            try:
                if self.ser.in_waiting > 0:
                    data = self.ser.read(self.ser.in_waiting)
                    self.tcp_sock.sendall(data)
                    self.log(f"[UART→TCP] {data.hex()}", "send")
            except (BrokenPipeError, ConnectionResetError) as e:
                self.log(f"发送失败: {str(e)}，尝试重新连接...")
                self.reconnect()
                break
            time.sleep(0.01)

    def tcp_to_uart(self):
        while self.running and self.ser and self.tcp_sock:
            try:
                data = self.tcp_sock.recv(1024)
                if data:
                    self.ser.write(data)
                    self.log(f"[TCP→UART] {data.hex()}", "receive")
            except (BlockingIOError, socket.timeout):
                pass
            except (ConnectionResetError, BrokenPipeError) as e:
                self.log(f"接收失败: {str(e)}，尝试重新连接...")
                self.reconnect()
                break
            time.sleep(0.01)

    def send_baudrate_cmd(self):
        if not self.running:
            self.log("请先建立连接")
            return
            
        new_baud = self.baudrate_entry.get()
        try:
            cmd = self.baudrate_cmd.format(new_baud).encode()
            self.tcp_sock.sendall(cmd)
            self.log(f"已发送波特率指令: {cmd.decode().strip()}")
            
            self.ser.baudrate = int(new_baud)
            self.log(f"本地波特率已更新为: {new_baud}")
            
        except Exception as e:
            self.log(f"指令发送失败: {str(e)}")

    def reconnect(self):
        self.disconnect_devices()
        time.sleep(3)
        if not self.running:
            self.connect_devices()

    def log(self, message, msg_type=None):
        self.log_area.configure(state="normal")
        self.log_area.insert(tk.END, f"{time.strftime('%H:%M:%S')} {message}\n", msg_type)
        # 限制日志最多保留500行
        lines = int(self.log_area.index('end-1c').split('.')[0])
        if lines > 500:
            self.log_area.delete(1.0, f"{lines-500}.0")
        self.log_area.see(tk.END)
        self.log_area.configure(state="disabled")

if __name__ == "__main__":
    root = tk.Tk()
    app = SerialBridgeGUI(root)
    root.mainloop()