"""系统资源监控模块"""
import os
import subprocess
import time
import psutil
import pynvml
from flask_socketio import SocketIO


# 初始化 NVIDIA GPU 监控
try:
    pynvml.nvmlInit()
    gpu_available = True
    gpu_count = pynvml.nvmlDeviceGetCount()
    # 获取CUDA版本
    try:
        cuda_version = pynvml.nvmlSystemGetCudaDriverVersion()
        # CUDA版本格式：major * 1000 + minor * 100，例如 12000 = 12.0
        cuda_major = cuda_version // 1000
        cuda_minor = (cuda_version % 1000) // 100
        cuda_version_str = f"{cuda_major}.{cuda_minor}"
    except:
        cuda_version_str = "未知"
except:
    gpu_available = False
    gpu_count = 0
    cuda_version_str = "未知"

# 存储历史数据（保存至少1小时的数据，每秒1个点 = 3600个点）
monitoring_data = {
    'cpu': [],
    'memory': [],
    'gpu': [],  # 平均GPU使用率（保留兼容性）
    'gpu_memory': [],  # 平均GPU显存使用率（保留兼容性）
    'gpus': {},  # 每个GPU的数据 {0: {'gpu': [], 'gpu_memory': []}, 1: {...}}
    'disk_read': [],  # 磁盘读取速度 (MB/s)
    'disk_write': [],  # 磁盘写入速度 (MB/s)
    'network_sent': [],  # 网络上传速度 (MB/s)
    'network_recv': [],  # 网络下载速度 (MB/s)
    'timestamps': []
}

# 用于计算I/O速度的上一次值
_last_disk_io = None
_last_net_io = None
_last_io_time = None


def get_available_cpu_count():
    """获取当前容器/进程可用的CPU核心数（从cgroup读取）"""
    try:
        # 方法1: 尝试读取 cgroup v2 的 cpu.max 文件
        try:
            with open('/sys/fs/cgroup/cpu.max', 'r') as f:
                content = f.read().strip()
                if content and content != 'max':
                    parts = content.split()
                    if len(parts) >= 2:
                        quota = int(parts[0])
                        period = int(parts[1])
                        if quota > 0 and period > 0:
                            return max(1, int(quota / period))
        except (FileNotFoundError, ValueError, IOError):
            pass
        
        # 方法2: 尝试读取 cgroup v1 的 cpu.cfs_quota_us 和 cpu.cfs_period_us
        try:
            with open('/sys/fs/cgroup/cpu/cpu.cfs_quota_us', 'r') as f:
                quota = int(f.read().strip())
            with open('/sys/fs/cgroup/cpu/cpu.cfs_period_us', 'r') as f:
                period = int(f.read().strip())
            
            # quota为-1表示无限制
            if quota > 0 and period > 0:
                return max(1, int(quota / period))
        except (FileNotFoundError, ValueError, IOError):
            pass
        
        # 方法3: 如果cgroup文件不可用，使用nproc命令
        result = subprocess.run(['nproc'], capture_output=True, text=True, timeout=1)
        if result.returncode == 0:
            return int(result.stdout.strip())
    except:
        pass
    
    # 最后备选方案
    try:
        return psutil.cpu_count(logical=True) or 1
    except:
        return 1


def get_available_memory():
    """获取当前容器/进程可用的内存大小（从cgroup读取，返回字节数）"""
    try:
        # 方法1: 尝试读取 cgroup v2 的 memory.max 文件
        try:
            with open('/sys/fs/cgroup/memory.max', 'r') as f:
                content = f.read().strip()
                if content and content != 'max':
                    memory_bytes = int(content)
                    if memory_bytes > 0:
                        return memory_bytes
        except (FileNotFoundError, ValueError, IOError):
            pass
        
        # 方法2: 尝试读取 cgroup v1 的 memory.limit_in_bytes
        try:
            with open('/sys/fs/cgroup/memory/memory.limit_in_bytes', 'r') as f:
                memory_bytes = int(f.read().strip())
                # 非常大的值（如9223372036854771712）通常表示无限制
                if memory_bytes > 0 and memory_bytes < 1024**5:  # 小于1PB，认为是有效限制
                    return memory_bytes
        except (FileNotFoundError, ValueError, IOError):
            pass
    except:
        pass
    
    # 如果cgroup文件不可用，返回None，让调用者使用psutil的结果
    return None


def get_disk_usage():
    """获取磁盘使用情况（系统盘和数据盘）"""
    disk_info = {}
    
    try:
        # 获取所有磁盘分区
        partitions = psutil.disk_partitions()
        
        # 系统盘：直接访问根分区（/），在容器环境中overlay可能不在partitions列表中
        try:
            usage = psutil.disk_usage('/')
            disk_info['system'] = {
                'mountpoint': '/',
                'total': usage.total / (1024**3),  # GB
                'used': usage.used / (1024**3),  # GB
                'free': usage.free / (1024**3),  # GB
                'percent': usage.percent
            }
        except (PermissionError, OSError):
            pass
        
        # 数据盘：优先查找 /root/autodl-tmp，然后查找其他常见的数据目录
        data_mountpoints = ['/root/autodl-tmp', '/autodl-fs', '/autodl-pub/data', '/data', '/mnt/data']
        data_disk = None
        
        # 先尝试查找指定的数据目录（优先 /root/autodl-tmp）
        for mountpoint in data_mountpoints:
            # 直接尝试访问路径，因为可能不在partitions列表中
            try:
                usage = psutil.disk_usage(mountpoint)
                disk_info['data'] = {
                    'mountpoint': mountpoint,
                    'total': usage.total / (1024**3),  # GB
                    'used': usage.used / (1024**3),  # GB
                    'free': usage.free / (1024**3),  # GB
                    'percent': usage.percent
                }
                data_disk = True
                break
            except (PermissionError, OSError, FileNotFoundError):
                # 如果直接访问失败，尝试从partitions列表查找
                for partition in partitions:
                    if partition.mountpoint == mountpoint:
                        try:
                            usage = psutil.disk_usage(partition.mountpoint)
                            disk_info['data'] = {
                                'mountpoint': partition.mountpoint,
                                'total': usage.total / (1024**3),  # GB
                                'used': usage.used / (1024**3),  # GB
                                'free': usage.free / (1024**3),  # GB
                                'percent': usage.percent
                            }
                            data_disk = True
                            break
                        except (PermissionError, OSError):
                            pass
                if data_disk:
                    break
        
        # 如果没找到，找最大的非系统分区（排除临时文件系统和特殊挂载点）
        if 'data' not in disk_info:
            max_size = 0
            excluded_mountpoints = ['/', '/dev', '/proc', '/sys', '/tmp', '/run', '/var/run']
            for partition in partitions:
                mountpoint = partition.mountpoint
                # 排除系统目录和临时文件系统
                if (mountpoint != '/' and 
                    mountpoint.startswith('/') and 
                    not any(mountpoint.startswith(excluded) for excluded in excluded_mountpoints) and
                    not mountpoint.startswith('/proc/') and
                    not mountpoint.startswith('/sys/') and
                    not mountpoint.startswith('/dev/')):
                    try:
                        usage = psutil.disk_usage(mountpoint)
                        size = usage.total
                        if size > max_size and size > 1024**3:  # 大于1GB
                            max_size = size
                            disk_info['data'] = {
                                'mountpoint': mountpoint,
                                'total': usage.total / (1024**3),  # GB
                                'used': usage.used / (1024**3),  # GB
                                'free': usage.free / (1024**3),  # GB
                                'percent': usage.percent
                            }
                    except (PermissionError, OSError):
                        pass
    except Exception as e:
        pass
    
    return disk_info


def get_disk_io_stats():
    """获取磁盘I/O统计（读写速度，单位：MB/s）"""
    global _last_disk_io, _last_io_time
    
    try:
        current_time = time.time()
        disk_io = psutil.disk_io_counters(perdisk=False)
        
        if disk_io is None:
            return {'read_speed': 0, 'write_speed': 0, 'read_iops': 0, 'write_iops': 0}
        
        if _last_disk_io is None or _last_io_time is None:
            # 第一次调用，只保存数据，不计算速度
            _last_disk_io = disk_io
            _last_io_time = current_time
            return {'read_speed': 0, 'write_speed': 0, 'read_iops': 0, 'write_iops': 0}
        
        # 计算时间差（秒）
        time_delta = current_time - _last_io_time
        if time_delta <= 0:
            time_delta = 1  # 避免除零
        
        # 计算增量
        read_bytes = disk_io.read_bytes - _last_disk_io.read_bytes
        write_bytes = disk_io.write_bytes - _last_disk_io.write_bytes
        read_count = disk_io.read_count - _last_disk_io.read_count
        write_count = disk_io.write_count - _last_disk_io.write_count
        
        # 计算速度（MB/s）
        read_speed = (read_bytes / time_delta) / (1024**2) if read_bytes >= 0 else 0
        write_speed = (write_bytes / time_delta) / (1024**2) if write_bytes >= 0 else 0
        
        # 计算IOPS
        read_iops = read_count / time_delta if read_count >= 0 else 0
        write_iops = write_count / time_delta if write_count >= 0 else 0
        
        # 保存当前值
        _last_disk_io = disk_io
        _last_io_time = current_time
        
        return {
            'read_speed': read_speed,
            'write_speed': write_speed,
            'read_iops': read_iops,
            'write_iops': write_iops
        }
    except Exception:
        return {'read_speed': 0, 'write_speed': 0, 'read_iops': 0, 'write_iops': 0}


def get_network_io_stats():
    """获取网络I/O统计（上传/下载速度，单位：MB/s）"""
    global _last_net_io, _last_io_time
    
    try:
        current_time = time.time()
        net_io = psutil.net_io_counters()
        
        if net_io is None:
            return {'sent_speed': 0, 'recv_speed': 0}
        
        if _last_net_io is None or _last_io_time is None:
            # 第一次调用，只保存数据，不计算速度
            _last_net_io = net_io
            if _last_io_time is None:
                _last_io_time = current_time
            return {'sent_speed': 0, 'recv_speed': 0}
        
        # 计算时间差（秒）
        time_delta = current_time - _last_io_time
        if time_delta <= 0:
            time_delta = 1  # 避免除零
        
        # 计算增量
        sent_bytes = net_io.bytes_sent - _last_net_io.bytes_sent
        recv_bytes = net_io.bytes_recv - _last_net_io.bytes_recv
        
        # 计算速度（MB/s）
        sent_speed = (sent_bytes / time_delta) / (1024**2) if sent_bytes >= 0 else 0
        recv_speed = (recv_bytes / time_delta) / (1024**2) if recv_bytes >= 0 else 0
        
        # 保存当前值
        _last_net_io = net_io
        
        return {
            'sent_speed': sent_speed,
            'recv_speed': recv_speed
        }
    except Exception:
        return {'sent_speed': 0, 'recv_speed': 0}


def get_system_stats():
    """获取系统资源使用情况"""
    stats = {}
    
    # CPU 使用率 - 显示所有核心的总和
    cpu_percents = psutil.cpu_percent(percpu=True, interval=0.1)
    stats['cpu'] = sum(cpu_percents)  # 所有核心的总和，16核满负荷就是1600%
    # 使用容器可用的CPU核心数，而不是所有CPU核心数
    stats['cpu_cores'] = get_available_cpu_count()
    
    # 内存使用情况
    memory = psutil.virtual_memory()
    # 获取容器内存限制（如果有）
    container_memory_limit = get_available_memory()
    if container_memory_limit:
        # 使用容器限制的内存
        memory_total_bytes = container_memory_limit
        memory_used_bytes = memory.used
        stats['memory_total'] = memory_total_bytes / (1024**3)  # GB
        stats['memory_used'] = memory_used_bytes / (1024**3)  # GB
        stats['memory'] = (memory_used_bytes / memory_total_bytes) * 100  # 百分比
    else:
        # 如果无法获取容器限制，使用系统内存
        stats['memory'] = memory.percent
        stats['memory_total'] = memory.total / (1024**3)  # GB
        stats['memory_used'] = memory.used / (1024**3)  # GB
    
    # CUDA版本信息
    stats['cuda_version'] = cuda_version_str
    
    # GPU 使用情况 - 支持多GPU，收集每个GPU的独立数据
    stats['gpus'] = {}
    if gpu_available and gpu_count > 0:
        try:
            # 获取所有GPU的使用率
            gpu_utils = []
            gpu_memories = []
            total_memory = 0
            used_memory = 0
            
            for i in range(gpu_count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(i)
                gpu_util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                gpu_util_value = gpu_util.gpu
                gpu_utils.append(gpu_util_value)
                
                mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
                gpu_mem = (mem_info.used / mem_info.total) * 100
                gpu_memories.append(gpu_mem)
                total_memory += mem_info.total
                used_memory += mem_info.used
                
                # 获取GPU名称
                try:
                    gpu_name_bytes = pynvml.nvmlDeviceGetName(handle)
                    if isinstance(gpu_name_bytes, bytes):
                        gpu_name = gpu_name_bytes.decode('utf-8')
                    else:
                        gpu_name = str(gpu_name_bytes)
                except:
                    gpu_name = f'GPU {i}'
                
                # 存储每个GPU的独立数据
                stats['gpus'][i] = {
                    'gpu': gpu_util_value,
                    'gpu_memory': gpu_mem,
                    'gpu_memory_total': mem_info.total / (1024**3),  # GB
                    'gpu_memory_used': mem_info.used / (1024**3),  # GB
                    'gpu_name': gpu_name
                }
            
            # 使用平均值（保留兼容性）
            stats['gpu'] = sum(gpu_utils) / len(gpu_utils) if gpu_utils else 0
            stats['gpu_memory'] = sum(gpu_memories) / len(gpu_memories) if gpu_memories else 0
            stats['gpu_memory_total'] = total_memory / (1024**3)  # GB
            stats['gpu_memory_used'] = used_memory / (1024**3)  # GB
            stats['gpu_count'] = gpu_count
        except Exception as e:
            stats['gpu'] = 0
            stats['gpu_memory'] = 0
            stats['gpu_memory_total'] = 0
            stats['gpu_memory_used'] = 0
            stats['gpu_count'] = 0
    else:
        stats['gpu'] = 0
        stats['gpu_memory'] = 0
        stats['gpu_memory_total'] = 0
        stats['gpu_memory_used'] = 0
        stats['gpu_count'] = 0
    
    # 磁盘I/O统计
    disk_io = get_disk_io_stats()
    stats['disk_read_speed'] = disk_io['read_speed']
    stats['disk_write_speed'] = disk_io['write_speed']
    stats['disk_read_iops'] = disk_io['read_iops']
    stats['disk_write_iops'] = disk_io['write_iops']
    
    # 网络I/O统计
    net_io = get_network_io_stats()
    stats['network_sent_speed'] = net_io['sent_speed']
    stats['network_recv_speed'] = net_io['recv_speed']
    
    # 磁盘使用情况
    disk_usage = get_disk_usage()
    stats['disk_system'] = disk_usage.get('system', None)
    stats['disk_data'] = disk_usage.get('data', None)
    
    return stats


def get_recent_history(hours=1):
    """获取最近指定小时的历史数据"""
    current_time = time.time() * 1000
    time_ago = current_time - (hours * 3600000)  # 转换为毫秒
    
    recent_indices = [i for i, ts in enumerate(monitoring_data['timestamps']) if ts >= time_ago]
    
    result = {
        'cpu': [],
        'memory': [],
        'gpu': [],
        'gpu_memory': [],
        'gpus': {},
        'disk_read': [],
        'disk_write': [],
        'network_sent': [],
        'network_recv': [],
        'timestamps': []
    }
    
    if recent_indices:
        result['cpu'] = [monitoring_data['cpu'][i] for i in recent_indices]
        result['memory'] = [monitoring_data['memory'][i] for i in recent_indices]
        result['gpu'] = [monitoring_data['gpu'][i] for i in recent_indices]
        result['gpu_memory'] = [monitoring_data['gpu_memory'][i] for i in recent_indices]
        result['disk_read'] = [monitoring_data['disk_read'][i] for i in recent_indices if i < len(monitoring_data['disk_read'])]
        result['disk_write'] = [monitoring_data['disk_write'][i] for i in recent_indices if i < len(monitoring_data['disk_write'])]
        result['network_sent'] = [monitoring_data['network_sent'][i] for i in recent_indices if i < len(monitoring_data['network_sent'])]
        result['network_recv'] = [monitoring_data['network_recv'][i] for i in recent_indices if i < len(monitoring_data['network_recv'])]
        result['timestamps'] = [monitoring_data['timestamps'][i] for i in recent_indices]
        
        # 处理每个GPU的历史数据
        for gpu_id in monitoring_data['gpus']:
            if gpu_id in monitoring_data['gpus']:
                result['gpus'][gpu_id] = {
                    'gpu': [monitoring_data['gpus'][gpu_id]['gpu'][i] for i in recent_indices if i < len(monitoring_data['gpus'][gpu_id]['gpu'])],
                    'gpu_memory': [monitoring_data['gpus'][gpu_id]['gpu_memory'][i] for i in recent_indices if i < len(monitoring_data['gpus'][gpu_id]['gpu_memory'])]
                }
    else:
        # 如果没有足够的数据，返回所有数据
        result['cpu'] = monitoring_data['cpu']
        result['memory'] = monitoring_data['memory']
        result['gpu'] = monitoring_data['gpu']
        result['gpu_memory'] = monitoring_data['gpu_memory']
        result['disk_read'] = monitoring_data['disk_read']
        result['disk_write'] = monitoring_data['disk_write']
        result['network_sent'] = monitoring_data['network_sent']
        result['network_recv'] = monitoring_data['network_recv']
        result['timestamps'] = monitoring_data['timestamps']
        result['gpus'] = monitoring_data['gpus']
    
    return result


def monitoring_thread(socketio: SocketIO):
    """监控线程，定期发送系统资源数据"""
    while True:
        stats = get_system_stats()
        timestamp = time.time() * 1000  # 毫秒时间戳
        
        # 更新历史数据（保留至少1小时的数据，3600个点）
        monitoring_data['cpu'].append(stats['cpu'])
        monitoring_data['memory'].append(stats['memory'])
        monitoring_data['gpu'].append(stats['gpu'])
        monitoring_data['gpu_memory'].append(stats['gpu_memory'])
        monitoring_data['disk_read'].append(stats.get('disk_read_speed', 0))
        monitoring_data['disk_write'].append(stats.get('disk_write_speed', 0))
        monitoring_data['network_sent'].append(stats.get('network_sent_speed', 0))
        monitoring_data['network_recv'].append(stats.get('network_recv_speed', 0))
        monitoring_data['timestamps'].append(timestamp)
        
        # 更新每个GPU的历史数据（确保gpu_id是字符串，以便JSON序列化）
        for gpu_id, gpu_data in stats.get('gpus', {}).items():
            gpu_id_str = str(gpu_id)  # 转换为字符串，确保JSON序列化一致
            if gpu_id_str not in monitoring_data['gpus']:
                monitoring_data['gpus'][gpu_id_str] = {'gpu': [], 'gpu_memory': []}
            monitoring_data['gpus'][gpu_id_str]['gpu'].append(gpu_data['gpu'])
            monitoring_data['gpus'][gpu_id_str]['gpu_memory'].append(gpu_data['gpu_memory'])
        
        # 限制历史数据长度（保留最近3600个点，约1小时）
        max_points = 3600
        for key in ['cpu', 'memory', 'gpu', 'gpu_memory', 'disk_read', 'disk_write', 'network_sent', 'network_recv', 'timestamps']:
            if len(monitoring_data[key]) > max_points:
                monitoring_data[key] = monitoring_data[key][-max_points:]
        
        # 限制每个GPU的历史数据长度（确保gpu_id是字符串）
        for gpu_id in list(monitoring_data['gpus'].keys()):
            gpu_id_str = str(gpu_id)  # 确保是字符串
            if gpu_id_str in monitoring_data['gpus']:
                for key in ['gpu', 'gpu_memory']:
                    if len(monitoring_data['gpus'][gpu_id_str][key]) > max_points:
                        monitoring_data['gpus'][gpu_id_str][key] = monitoring_data['gpus'][gpu_id_str][key][-max_points:]
        
        # 计算最近1小时的数据
        recent_history = get_recent_history(1)
        
        # 准备全部历史数据（包含每个GPU）
        history_all = {
            'cpu': monitoring_data['cpu'],
            'memory': monitoring_data['memory'],
            'gpu': monitoring_data['gpu'],
            'gpu_memory': monitoring_data['gpu_memory'],
            'disk_read': monitoring_data['disk_read'],
            'disk_write': monitoring_data['disk_write'],
            'network_sent': monitoring_data['network_sent'],
            'network_recv': monitoring_data['network_recv'],
            'gpus': monitoring_data['gpus'],
            'timestamps': monitoring_data['timestamps']
        }
        
        # 通过 WebSocket 发送数据（包含全部数据和最近1小时数据）
        socketio.emit('system_stats', {
            'stats': stats,
            'history_all': history_all,
            'history_1h': recent_history
        })
        
        time.sleep(1)  # 每秒更新一次

