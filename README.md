# LightParser V2.3 串口调试工具

这是LightParser串口调试工具的V2.3版本，具有基本的串口通信和虚拟串口管理功能。

## 功能特点

- 物理串口通信调试
- 虚拟串口对创建与管理（基于 com0com 驱动）
- 图形用户界面操作
- 支持数据发送和接收显示

## 文件说明

- [gui_v2.3.py](file:///c%3A/Users/czy/Desktop/git_intr/gui_v2.3.py) - 主程序文件，包含GUI界面和核心功能
- [requirements.txt](file:///c%3A/Users/czy/Desktop/git_intr/v2.3/requirements.txt) - Python依赖包列表

## 运行环境

- Python 3.x
- pyserial
- tkinter (通常随Python一起安装)
- com0com 虚拟串口驱动（用于虚拟串口功能）

## 安装依赖

```bash
pip install -r requirements.txt
```

或者手动安装:

```bash
pip install pyserial
```

## 使用方法

直接运行源码：
```bash
python gui_v2.3.py
```

## 功能说明

### 物理串口通信
1. 从串口列表中选择可用的串口设备
2. 设置合适的波特率
3. 点击"打开串口"建立连接
4. 在发送区域输入数据并发送
5. 接收区域会实时显示收到的数据

### 虚拟串口管理
1. 点击"虚拟串口管理"按钮打开虚拟串口管理窗口
2. 在管理窗口中可以看到现有的虚拟串口对列表
3. 可以创建新的虚拟串口对
4. 可以删除不需要的虚拟串口对

## 注意事项

1. 虚拟串口功能需要安装 com0com 驱动
2. 部分功能可能需要管理员权限运行
3. 此版本为基础功能版本，后续会有更多功能增强