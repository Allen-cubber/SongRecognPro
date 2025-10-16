import sys
import os

def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

class srConfig(object):
    audio_frame_rate = 44100
    audio_extension = ".mp3"
    # 重要：修改这里以连接到你的数据库
    db_path = resource_path('songrecogn.db')
    sqlalchemy_address = f'sqlite:///{db_path}'
    support_audio = [".mp3",".m4a"]
    mysql_max_connection = 128
    mysql_insert_number = 20000
    max_audio_process_num = 8
    max_process_num = 8
    enable_console_msg = True
    # if search subdirectories when using addAudioFromDir
    search_subdirectories = False
    def __init__(self):
        pass