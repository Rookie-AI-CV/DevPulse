"""WebSocket 路由模块"""
import time
import math
from flask_socketio import SocketIO, emit
from monitors.system_monitor import get_system_stats, get_recent_history, monitoring_data
from monitors.csv_monitor import csv_data
from utils.config import CSV_PATH, BATCH_SIZE_VALUE, X_AXIS_NAME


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

