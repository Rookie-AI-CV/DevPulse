"""WebSocket 路由模块"""
import os
import pty
import select
import threading
import time
import math
from flask import request
from flask_socketio import SocketIO, emit
from monitors.system_monitor import get_system_stats, get_recent_history, monitoring_data
from monitors.csv_monitor import csv_data
from utils.config import CSV_PATH, BATCH_SIZE_VALUE, X_AXIS_NAME

# 存储终端会话
terminal_sessions = {}


def register_websocket_handlers(socketio: SocketIO):
    """注册 WebSocket 事件处理器"""
    
    @socketio.on('connect')
    def handle_connect():
        """客户端连接时"""
        try:
            # 先发送连接确认
            emit('connected', {'status': '已连接'})
        except Exception as e:
            # 如果连接确认失败，记录错误但不继续
            import traceback
            traceback.print_exc()
            return
        
        try:
            # 发送当前状态
            stats = get_system_stats()
            
            # 计算最近1小时的数据
            recent_history = get_recent_history(1)
            
            # 准备全部历史数据（包含每个GPU）
            history_all = {
                'cpu': monitoring_data.get('cpu', []),
                'memory': monitoring_data.get('memory', []),
                'gpu': monitoring_data.get('gpu', []),
                'gpu_memory': monitoring_data.get('gpu_memory', []),
                'gpus': monitoring_data.get('gpus', {}),
                'timestamps': monitoring_data.get('timestamps', [])
            }
            
            emit('system_stats', {
                'stats': stats,
                'history_all': history_all,
                'history_1h': recent_history
            })
        except Exception as e:
            # 如果发送系统状态失败，记录错误但继续
            import traceback
            traceback.print_exc()
        
        try:
            # 如果 CSV 数据已加载，发送 CSV 数据
            if CSV_PATH and csv_data.get('columns'):
                # 将NaN转换为null以便JSON序列化
                cleaned_data = {}
                for col in csv_data.get('columns', []):
                    if col in csv_data.get('data', {}):
                        cleaned_data[col] = [
                            None if (isinstance(v, float) and math.isnan(v)) else v 
                            for v in csv_data['data'][col]
                        ]
                
                emit('csv_data', {
                    'columns': csv_data['columns'],
                    'data': cleaned_data,
                    'x_axis_values': csv_data.get('x_axis_values', []),
                    'batch_size': BATCH_SIZE_VALUE,
                    'x_axis_name': X_AXIS_NAME,
                    'csv_path': CSV_PATH
                })
        except Exception as e:
            # 如果发送CSV数据失败，记录错误但继续
            import traceback
            traceback.print_exc()
    
    @socketio.on('disconnect')
    def handle_disconnect():
        """客户端断开连接时"""
        # 清理终端会话
        session_id = request.sid
        if session_id in terminal_sessions:
            try:
                terminal_info = terminal_sessions[session_id]
                os.close(terminal_info['fd'])
                terminal_info['process'].terminate()
            except:
                pass
            finally:
                del terminal_sessions[session_id]
    
    @socketio.on('terminal_start')
    def handle_terminal_start():
        """启动终端"""
        try:
            session_id = request.sid
            
            # 如果会话已存在，先清理
            if session_id in terminal_sessions:
                try:
                    terminal_info = terminal_sessions[session_id]
                    os.close(terminal_info['fd'])
                    terminal_info['process'].terminate()
                except:
                    pass
            
            # 创建新的伪终端
            pid, fd = pty.fork()
            
            if pid == 0:
                # 子进程：启动 shell
                os.environ['TERM'] = 'xterm-256color'
                os.environ['HOME'] = os.path.expanduser('~')
                os.chdir(os.path.expanduser('~'))
                os.execvpe('bash', ['bash'], os.environ)
            else:
                # 父进程：存储会话信息
                terminal_sessions[session_id] = {
                    'fd': fd,
                    'process': pid,
                    'thread': None
                }
                
                # 设置初始终端大小
                import fcntl
                import struct
                import termios
                rows, cols = 24, 80
                size = struct.pack('HHHH', rows, cols, 0, 0)
                fcntl.ioctl(fd, termios.TIOCSWINSZ, size)
                
                # 启动读取线程（使用 socketio.start_background_task 以确保正确的上下文）
                def read_terminal(sid, file_desc):
                    import time
                    try:
                        while sid in terminal_sessions:
                            if file_desc in select.select([file_desc], [], [], 0.1)[0]:
                                try:
                                    data = os.read(file_desc, 1024)
                                    if data:
                                        decoded_data = data.decode('utf-8', errors='ignore')
                                        socketio.emit('terminal_output', {'output': decoded_data}, room=sid)
                                    else:
                                        break
                                except OSError:
                                    break
                            time.sleep(0.01)  # 避免 CPU 占用过高
                    except Exception as e:
                        try:
                            socketio.emit('terminal_output', {'output': f'\r\n终端读取错误: {str(e)}\r\n'}, room=sid)
                        except:
                            pass
                
                thread = socketio.start_background_task(read_terminal, session_id, fd)
                terminal_sessions[session_id]['thread'] = thread
                
                # 等待一小段时间让 shell 初始化，然后触发初始输出
                import time
                time.sleep(0.1)
                # 发送一个空命令来触发 prompt 显示（通过写入换行符）
                try:
                    os.write(fd, b'\n')
                except:
                    pass
                
        except Exception as e:
            import traceback
            traceback.print_exc()
            try:
                emit('terminal_output', {'output': f'\r\n错误: {str(e)}\r\n'})
            except:
                pass
    
    @socketio.on('terminal_input')
    def handle_terminal_input(data):
        """处理终端输入"""
        try:
            session_id = request.sid
            if session_id in terminal_sessions:
                fd = terminal_sessions[session_id]['fd']
                os.write(fd, data['data'].encode('utf-8'))
        except Exception as e:
            pass
    
    @socketio.on('terminal_resize')
    def handle_terminal_resize(data):
        """处理终端大小变化"""
        try:
            session_id = request.sid
            if session_id in terminal_sessions:
                fd = terminal_sessions[session_id]['fd']
                import fcntl
                import struct
                import termios
                rows = data.get('rows', 24)
                cols = data.get('cols', 80)
                size = struct.pack('HHHH', rows, cols, 0, 0)
                fcntl.ioctl(fd, termios.TIOCSWINSZ, size)
        except Exception as e:
            pass
    
    @socketio.on('terminal_stop')
    def handle_terminal_stop():
        """停止终端"""
        try:
            session_id = request.sid
            if session_id in terminal_sessions:
                terminal_info = terminal_sessions[session_id]
                os.close(terminal_info['fd'])
                terminal_info['process'].terminate()
                del terminal_sessions[session_id]
        except Exception as e:
            pass

