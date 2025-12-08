"""日志文件监控模块"""
import os
import time
from flask_socketio import SocketIO
from utils.ansi_converter import ansi_to_html
from utils.config import LOG_PATH


def log_monitoring_thread(socketio: SocketIO):
    """日志监控线程，定期读取日志文件"""
    if not LOG_PATH or not os.path.exists(LOG_PATH):
        return
    
    last_position = 0
    while True:
        try:
            with open(LOG_PATH, 'r', encoding='utf-8', errors='ignore') as f:
                f.seek(last_position)
                new_lines = f.readlines()
                last_position = f.tell()
                
                if new_lines:
                    # 发送新的日志行（转换 ANSI 转义序列为 HTML）
                    for line in new_lines:
                        html_line = ansi_to_html(line.rstrip())
                        socketio.emit('log_line', {'line': html_line, 'raw_line': line.rstrip()})
        except Exception as e:
            socketio.emit('log_error', {'error': str(e)})
        
        time.sleep(0.5)  # 每0.5秒检查一次


def get_logs(limit=100):
    """获取日志文件内容"""
    if not LOG_PATH or not os.path.exists(LOG_PATH):
        return None
    
    try:
        with open(LOG_PATH, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
            # 转换 ANSI 转义序列为 HTML
            html_logs = [ansi_to_html(line.rstrip()) for line in lines[-limit:]]
            return {
                'logs': html_logs,
                'log_path': LOG_PATH
            }
    except Exception as e:
        return {'error': str(e), 'log_path': LOG_PATH}

