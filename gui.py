import sys
import os

def resource_path(relative_path):
    """ 获取资源的绝对路径，无论是开发环境还是打包后的环境 """
    try:
        # PyInstaller 创建的临时文件夹，并将路径存储在 _MEIPASS 中
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

import json
import shutil
from mutagen.mp3 import MP3, HeaderNotFoundError
from mutagen.id3 import ID3
from mutagen.easyid3 import EasyID3
from mutagen.m4a import M4A

from PyQt5.QtWidgets import (QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout, QFileDialog, QLabel,
                             QMessageBox, QProgressBar, QStyle, QSlider, QFrame, QListWidget, QListWidgetItem,
                             QSplitter)
from PyQt5.QtCore import QThread, pyqtSignal, Qt, QUrl
from PyQt5.QtGui import QPixmap, QImage, QFont
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent

# 确保在导入 pydub 之前设置好 FFmpeg 路径
try:
    import imageio_ffmpeg

    ffmpeg_exe_path = imageio_ffmpeg.get_ffmpeg_exe()
    ffmpeg_directory = os.path.dirname(ffmpeg_exe_path)
    os.environ['PATH'] += os.pathsep + ffmpeg_directory
except ImportError:
    print("--- [WARNING] imageio_ffmpeg not found. FFmpeg might not be available. ---")

from srModule.Model import Audio
from srModule.Database import Songs
from srModule import AudioDecoder

# -----------------------------------------------------------------------------
# 配置文件读写
# -----------------------------------------------------------------------------
SETTINGS_FILE = resource_path('settings.json') # 使用辅助函数

def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        # 如果打包后的程序找不到配置文件，就在用户目录创建一个
        app_data_path = os.path.join(os.path.expanduser('~'), 'SongRecognPro')
        os.makedirs(app_data_path, exist_ok=True)
        user_settings_file = os.path.join(app_data_path, 'settings.json')
        if not os.path.exists(user_settings_file):
            with open(user_settings_file, 'w', encoding='utf-8') as f:
                json.dump({"library_path": ""}, f, indent=4)
        return {"library_path": ""} # 返回空路径，让用户设置
    with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_settings(settings):
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(settings, f, indent=4)


# ... (深色主题样式表代码不变, 此处省略) ...
dark_stylesheet = """
    QWidget { background-color: #2b2b2b; color: #f0f0f0; font-family: Arial, sans-serif; }
    QPushButton { background-color: #555; color: #f0f0f0; border: 1px solid #666; padding: 10px; border-radius: 5px; font-size: 14px; }
    QPushButton:hover { background-color: #666; } QPushButton:pressed { background-color: #777; }
    QLabel { font-size: 14px; }
    QProgressBar { border: 1px solid #666; border-radius: 5px; text-align: center; color: #f0f0f0; }
    QProgressBar::chunk { background-color: #007acc; border-radius: 4px; }
    QSlider::groove:horizontal { border: 1px solid #444; height: 8px; background: #333; margin: 2px 0; border-radius: 4px; }
    QSlider::handle:horizontal { background: #007acc; border: 1px solid #007acc; width: 16px; margin: -4px 0; border-radius: 8px; }
    QFrame { border: 1px solid #444; border-radius: 5px; }
    QListWidget { border: 1px solid #444; background-color: #3c3c3c; }
    QListWidget::item { padding: 5px; }
    QListWidget::item:hover { background-color: #4a4a4a; }
    QListWidget::item:selected { background-color: #007acc; }
    QSplitter::handle { background-color: #555; }
"""


# -----------------------------------------------------------------------------
# 后台工作线程 (增强版)
# -----------------------------------------------------------------------------
class ProcessSongsWorker(QThread):
    progress = pyqtSignal(int, int, str)
    finished = pyqtSignal(str)

    def __init__(self, filepaths_to_process):
        super().__init__()
        self.filepaths = filepaths_to_process

    def run(self):
        try:
            total = len(self.filepaths)
            for i, filepath in enumerate(self.filepaths):
                filename = os.path.basename(filepath)
                self.progress.emit(i + 1, total, filename)

                song = Audio.initFromFile(filepath)

                if not song.isFingerprinted():
                    song.getId(new=True)
                    song.read()
                    song.getFingerprints()
                    song.startInsertFingerprints()

            self.finished.emit("处理完成！")
        except Exception as e:
            self.finished.emit(f"处理出错: {e}")


# -----------------------------------------------------------------------------
# 主窗口 UI (最终版)
# -----------------------------------------------------------------------------
class SongRecognApp(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.ensure_library_path()
        self.player = QMediaPlayer()
        self.initUI()
        self.load_library_to_list()

    def ensure_library_path(self):
        path = self.settings.get("library_path")
        if not path or not os.path.isdir(path):
            default_path = os.path.join(os.getcwd(), "MusicLibrary")
            os.makedirs(default_path, exist_ok=True)
            self.settings["library_path"] = default_path
            save_settings(self.settings)

    def initUI(self):
        self.setWindowTitle('SongRecogn Pro - 音乐识别与管理')
        self.setGeometry(100, 100, 1200, 700)
        self.setStyleSheet(dark_stylesheet)

        main_layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Horizontal)

        left_panel = QFrame()
        left_layout = QVBoxLayout(left_panel)
        left_panel.setFixedWidth(200)

        self.add_file_button = QPushButton("添加单曲")
        self.add_dir_button = QPushButton("添加文件夹")
        self.scan_library_button = QPushButton("扫描/更新音乐库")
        self.set_library_path_button = QPushButton("设置音乐库目录")
        self.recognize_button = QPushButton("识别音频片段")

        self.add_file_button.clicked.connect(self.add_file)
        self.add_dir_button.clicked.connect(self.add_directory)
        self.scan_library_button.clicked.connect(self.scan_library)
        self.set_library_path_button.clicked.connect(self.set_library_path)
        self.recognize_button.clicked.connect(self.recognize_song)

        left_layout.addWidget(self.add_file_button)
        left_layout.addWidget(self.add_dir_button)
        left_layout.addWidget(self.scan_library_button)
        left_layout.addWidget(self.set_library_path_button)
        left_layout.addStretch()
        left_layout.addWidget(self.recognize_button)

        center_panel = QFrame()
        center_layout = QVBoxLayout(center_panel)
        self.song_list_widget = QListWidget()
        self.song_list_widget.itemClicked.connect(self.on_song_selected)
        center_layout.addWidget(QLabel("音乐库"))
        center_layout.addWidget(self.song_list_widget)

        right_panel = QFrame()
        right_layout = QVBoxLayout(right_panel)

        self.progress_bar = QProgressBar(self)
        self.progress_label = QLabel("欢迎使用！", self)
        self.progress_label.setAlignment(Qt.AlignCenter)
        right_layout.addWidget(self.progress_bar)
        right_layout.addWidget(self.progress_label)

        result_frame = QFrame()
        result_layout = QHBoxLayout(result_frame)

        cover_layout = QVBoxLayout()
        cover_layout.addStretch()
        self.album_cover_label = QLabel(self)
        self.album_cover_label.setFixedSize(250, 250)
        self.album_cover_label.setScaledContents(True)
        self.album_cover_label.setAlignment(Qt.AlignCenter)
        self.album_cover_label.setText("专辑封面")
        cover_layout.addWidget(self.album_cover_label)
        cover_layout.addStretch()

        info_layout = QVBoxLayout()
        self.song_title_label = QLabel("歌曲: 未选择")
        self.song_artist_label = QLabel("歌手: 未选择")
        self.match_info_label = QLabel("")
        self.song_title_label.setFont(QFont("Arial", 18, QFont.Bold))
        info_layout.addWidget(self.song_title_label)
        info_layout.addWidget(self.song_artist_label)
        info_layout.addWidget(self.match_info_label)
        info_layout.addStretch()

        result_layout.addLayout(cover_layout)
        result_layout.addLayout(info_layout)
        result_layout.setStretch(1, 1)

        player_frame = QFrame()
        player_layout = QVBoxLayout(player_frame)
        self.position_slider = QSlider(Qt.Horizontal)
        self.position_slider.sliderMoved.connect(self.set_position)
        time_layout = QHBoxLayout()
        self.current_time_label = QLabel("00:00")
        self.total_time_label = QLabel("00:00")
        time_layout.addWidget(self.current_time_label)
        time_layout.addStretch()
        time_layout.addWidget(self.total_time_label)
        buttons_layout = QHBoxLayout()
        self.play_button = QPushButton()
        self.play_button.setIcon(self.style().standardIcon(QStyle.SP_MediaPlay))
        self.play_button.setEnabled(False)
        self.play_button.clicked.connect(self.play_music)
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setFixedWidth(150)
        self.volume_slider.setValue(75)
        self.volume_slider.valueChanged.connect(self.set_volume)
        buttons_layout.addStretch()
        buttons_layout.addWidget(self.play_button)
        buttons_layout.addStretch()
        buttons_layout.addWidget(QLabel("音量:"))
        buttons_layout.addWidget(self.volume_slider)
        player_layout.addWidget(self.position_slider)
        player_layout.addLayout(time_layout)
        player_layout.addLayout(buttons_layout)

        right_layout.addWidget(result_frame)
        right_layout.addWidget(player_frame)

        splitter.addWidget(left_panel)
        splitter.addWidget(center_panel)
        splitter.addWidget(right_panel)
        splitter.setSizes([200, 300, 600])
        main_layout.addWidget(splitter)

        self.player.stateChanged.connect(self.update_play_button_state)
        self.player.positionChanged.connect(self.update_position)
        self.player.durationChanged.connect(self.update_duration)
        self.player.error.connect(self.handle_player_error)

    # --- 音乐库管理 ---
    def set_library_path(self):
        dir_path = QFileDialog.getExistingDirectory(self, "选择你的音乐库文件夹")
        if dir_path:
            self.settings["library_path"] = dir_path
            save_settings(self.settings)
            QMessageBox.information(self, "成功", f"音乐库路径已更新为:\n{dir_path}")
            self.load_library_to_list()

    def process_files(self, file_paths):
        library_path = self.settings["library_path"]
        final_paths_to_process = []

        for path in file_paths:
            if os.path.normpath(os.path.dirname(path)) != os.path.normpath(library_path):
                try:
                    dest_path = os.path.join(library_path, os.path.basename(path))
                    if not os.path.exists(dest_path):
                        shutil.copy(path, dest_path)
                    final_paths_to_process.append(dest_path)
                except Exception as e:
                    print(f"无法复制文件 {path}: {e}")
            else:
                final_paths_to_process.append(path)

        self.toggle_buttons(False)
        self.worker = ProcessSongsWorker(final_paths_to_process)
        self.worker.progress.connect(self.update_progress)
        self.worker.finished.connect(self.on_processing_finished)
        self.worker.start()

    def add_file(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "选择要添加的单曲", "", "音频文件 (*.mp3 *.m4a)")
        if file_path:
            self.process_files([file_path])

    def add_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "选择要添加的文件夹")
        if dir_path:
            paths_to_add = []
            for root, _, files in os.walk(dir_path):
                for file in files:
                    if file.lower().endswith(('.mp3', '.m4a')):
                        paths_to_add.append(os.path.join(root, file))
            if paths_to_add:
                self.process_files(paths_to_add)

    def scan_library(self):
        library_path = self.settings["library_path"]
        disk_songs = set()
        for root, _, files in os.walk(library_path):
            for file in files:
                if file.lower().endswith(('.mp3', '.m4a')):
                    disk_songs.add(os.path.join(root, file))

        db_session = Audio.db()
        db_songs = {song.filepath for song in db_session.query(Songs.filepath).all()}
        db_session.close()

        new_songs = list(disk_songs - db_songs)

        if new_songs:
            self.process_files(new_songs)
        else:
            self.progress_label.setText("音乐库已是最新，无需更新。")

    def load_library_to_list(self):
        self.song_list_widget.clear()
        db_session = Audio.db()
        all_songs = db_session.query(Songs).order_by(Songs.name).all()
        db_session.close()
        for song in all_songs:
            item = QListWidgetItem(song.name)
            item.setData(Qt.UserRole, song.filepath)
            self.song_list_widget.addItem(item)

    def on_song_selected(self, item):
        filepath = item.data(Qt.UserRole)
        self.reset_player()
        if filepath and os.path.exists(filepath):
            self.display_song_info(filepath)
            absolute_path = os.path.abspath(filepath)
            media_url = QUrl.fromLocalFile(absolute_path)
            self.player.setMedia(QMediaContent(media_url))
            self.play_button.setEnabled(True)
        else:
            self.reset_display()
            self.match_info_label.setText("错误：文件不存在！")

    # --- 识别与进度 ---
    def recognize_song(self):
        # ... (识别逻辑与上一版本相同, 确保高亮功能正常)
        self.reset_player()
        file_path, _ = QFileDialog.getOpenFileName(self, "选择要识别的音频片段", "", "音频文件 (*.mp3 *.m4a)")
        if not file_path:
            return

        self.progress_label.setText(f"正在识别: {os.path.basename(file_path)}...")
        self.toggle_buttons(False)
        QApplication.processEvents()

        song_to_recognize = Audio.initFromFile(file_path)
        song_to_recognize.read()
        song_to_recognize.getFingerprints()
        result = song_to_recognize.recognize()
        self.toggle_buttons(True)

        if result and result.get("count", 0) > 0:
            db_session = Audio.db()
            song_in_db = db_session.query(Songs).filter_by(id=result['id']).first()
            db_session.close()

            if not song_in_db:
                self.progress_label.setText("识别成功，但无法在数据库中找到歌曲详情。")
                return

            self.progress_label.setText("识别成功！")

            for i in range(self.song_list_widget.count()):
                item = self.song_list_widget.item(i)
                if item.data(Qt.UserRole) == song_in_db.filepath:
                    self.song_list_widget.setCurrentItem(item)
                    self.on_song_selected(item)
                    self.match_info_label.setText(f"匹配度: {result['count']} 个指纹")
                    break
        else:
            self.progress_label.setText("识别失败，数据库中没有匹配的歌曲。")
            self.reset_display()

    def update_progress(self, current, total, filename):
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(current)
        self.progress_label.setText(f"处理中 ({current}/{total}): {filename}")

    def on_processing_finished(self, message):
        self.progress_label.setText(message)
        self.toggle_buttons(True)
        self.load_library_to_list()

    def toggle_buttons(self, enabled):
        for button in [self.add_file_button, self.add_dir_button, self.scan_library_button,
                       self.set_library_path_button, self.recognize_button]:
            button.setEnabled(enabled)

    # --- 显示和播放器逻辑 (最终修复版) ---
    def display_song_info(self, filepath):
        title, artist, image_data = "未知歌曲", "未知歌手", None
        filename = os.path.basename(filepath)

        try:
            if filepath.lower().endswith('.mp3'):
                try:
                    audio = EasyID3(filepath)
                    title = audio.get('title', [filename])[0]
                    artist = audio.get('artist', ['未知歌手'])[0]
                except HeaderNotFoundError:  # 如果EasyID3失败，尝试用标准ID3
                    pass

                audio_full = ID3(filepath)
                artwork = audio_full.getall('APIC:')
                if artwork:
                    image_data = artwork[0].data

            elif filepath.lower().endswith('.m4a'):
                audio = M4A(filepath)
                title = audio.get('\xa9nam', [filename])[0]
                artist = audio.get('\xa9ART', ['未知歌手'])[0]
                if 'covr' in audio and audio['covr']:
                    image_data = audio['covr'][0]

        except Exception as e:
            print(f"读取元数据失败 for {filepath}: {e}")
            title = filename  # 如果所有方法都失败了，就用文件名

        self.song_title_label.setText(f"歌曲: {title}")
        self.song_artist_label.setText(f"歌手: {artist}")

        if image_data:
            image = QImage.fromData(image_data)
            self.album_cover_label.setPixmap(QPixmap.fromImage(image))
        else:
            self.album_cover_label.setText("无封面")
            self.album_cover_label.setPixmap(QPixmap())  # 清空图片

    # ... (reset_*, play_music, update_*, set_*, handle_player_error 函数与上一版本相同) ...
    def reset_display(self):
        self.song_title_label.setText("歌曲: 未选择")
        self.song_artist_label.setText("歌手: 未选择")
        self.match_info_label.setText("")
        self.album_cover_label.setText("专辑封面")
        self.album_cover_label.setPixmap(QPixmap())
        self.current_time_label.setText("00:00")
        self.total_time_label.setText("00:00")
        self.position_slider.setValue(0)

    def reset_player(self):
        self.player.stop()
        self.play_button.setEnabled(False)
        self.reset_display()

    def play_music(self):
        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def update_play_button_state(self, state):
        if state == QMediaPlayer.PlayingState:
            self.play_button.setIcon(self.style().standardIcon(QStyle.SP_MediaPause))
        else:
            self.play_button.setIcon(self.style().standardIcon(QStyle.SP_MediaPlay))

    def update_position(self, position):
        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(position)
        self.current_time_label.setText(f"{position // 60000:02d}:{position // 1000 % 60:02d}")

    def update_duration(self, duration):
        self.position_slider.setRange(0, duration)
        self.total_time_label.setText(f"{duration // 60000:02d}:{duration // 1000 % 60:02d}")

    def set_position(self, position):
        self.player.setPosition(position)

    def set_volume(self, volume):
        self.player.setVolume(volume)

    def handle_player_error(self):
        error_string = self.player.errorString()
        if error_string:
            QMessageBox.critical(self, "播放器错误", f"播放时发生错误: {error_string}")
            self.reset_player()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    ex = SongRecognApp()
    ex.show()
    sys.exit(app.exec_())