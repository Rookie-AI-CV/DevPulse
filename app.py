"""DevPulse 主应用文件"""
import threading
from flask import Flask, render_template
from flask_socketio import SocketIO

from utils.config import LOG_PATH, CSV_PATH, reload_config
from monitors.system_monitor import monitoring_thread
from monitors.log_monitor import log_monitoring_thread
from monitors.csv_monitor import csv_monitoring_thread
from routes.api_routes import api_bp
from routes.websocket_routes import register_websocket_handlers

# 创建 Flask 应用
app = Flask(__name__)
app.config['SECRET_KEY'] = 'devpulse-secret-key'
# 使用 async_mode='threading' 避免与 Werkzeug 的冲突
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# 注册蓝图
app.register_blueprint(api_bp, url_prefix='/api')

# 注册 WebSocket 处理器
register_websocket_handlers(socketio)

# 全局变量存储监控线程对象和停止标志
monitoring_thread_obj = None
log_thread_obj = None
log_thread_stop = threading.Event()
csv_thread_obj = None
csv_thread_stop = threading.Event()


def start_log_monitoring():
    """启动日志监控线程"""
    global log_thread_obj, log_thread_stop
    
    # 停止现有线程
    if log_thread_obj and log_thread_obj.is_alive():
        log_thread_stop.set()
        log_thread_obj.join(timeout=2)
    
    # 重新加载配置
    reload_config()
    from utils.config import LOG_PATH
    
    # 启动新线程
    if LOG_PATH:
        log_thread_stop = threading.Event()
        log_thread_obj = threading.Thread(
            target=log_monitoring_thread, 
            args=(socketio, log_thread_stop), 
            daemon=True
        )
        log_thread_obj.start()


def start_csv_monitoring():
    """启动CSV监控线程"""
    global csv_thread_obj, csv_thread_stop
    
    # 停止现有线程
    if csv_thread_obj and csv_thread_obj.is_alive():
        csv_thread_stop.set()
        csv_thread_obj.join(timeout=2)
    
    # 重新加载配置
    reload_config()
    from utils.config import CSV_PATH
    
    # 启动新线程
    if CSV_PATH:
        csv_thread_stop = threading.Event()
        csv_thread_obj = threading.Thread(
            target=csv_monitoring_thread, 
            args=(socketio, csv_thread_stop), 
            daemon=True
        )
        csv_thread_obj.start()


@app.route('/')
def index():
    """主页面"""
    return render_template('index.html')


if __name__ == '__main__':
    # 启动系统监控线程
    monitoring_thread_obj = threading.Thread(target=monitoring_thread, args=(socketio,), daemon=True)
    monitoring_thread_obj.start()
    
    # 启动日志监控线程
    start_log_monitoring()
    
    # 启动 CSV 监控线程
    start_csv_monitoring()
    
    # 启动 Flask 应用
    # 使用 eventlet 作为服务器（已在 requirements.txt 中安装）
    socketio.run(app, host='0.0.0.0', port=6008, debug=True, allow_unsafe_werkzeug=True)
