# modern_gui.py (已集成实时识别功能，并包含调试代码)

import sys
import os
import json
import shutil
import tempfile
import time

# --- 新增导入 ---
try:
    import sounddevice as sd
    import numpy as np
    from scipy.io.wavfile import write as write_wav

    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    print("--- [WARNING] sounddevice, numpy, or scipy not found. Live recognition will be disabled. ---")
    SOUNDDEVICE_AVAILABLE = False

from mutagen.mp3 import MP3, HeaderNotFoundError
from mutagen.id3 import ID3
from mutagen.easyid3 import EasyID3
from mutagen.m4a import M4A

from PyQt5.QtWidgets import (QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout, QFileDialog, QLabel,
                             QMessageBox, QProgressBar, QStyle, QSlider, QFrame, QListWidget, QListWidgetItem,
                             QSplitter, QGraphicsDropShadowEffect, QSizePolicy)
from PyQt5.QtCore import QThread, pyqtSignal, Qt, QUrl, QSize, QPropertyAnimation, QEasingCurve
from PyQt5.QtGui import (QPixmap, QImage, QFont, QColor, QIcon, QFontDatabase, qRgb, QPainter, QBrush,
                         QRadialGradient)
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
from PyQt5.QtSvg import QSvgWidget

# --- 确保在导入 pydub 之前设置好 FFmpeg 路径 (与原代码相同) ---
try:
    import imageio_ffmpeg

    ffmpeg_exe_path = imageio_ffmpeg.get_ffmpeg_exe()
    ffmpeg_directory = os.path.dirname(ffmpeg_exe_path)
    os.environ['PATH'] += os.pathsep + ffmpeg_directory
except ImportError:
    print("--- [WARNING] imageio_ffmpeg not found. FFmpeg might not be available. ---")

from srModule.Model import Audio
from srModule.Database import Songs

# -----------------------------------------------------------------------------
# 配置文件读写 (与原代码相同)
# -----------------------------------------------------------------------------
SETTINGS_FILE = 'settings.json'


def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        return {"library_path": ""}
    with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_settings(settings):
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(settings, f, indent=4)


# -----------------------------------------------------------------------------
# 样式表 (与原代码相同)
# -----------------------------------------------------------------------------
MODERN_STYLESHEET_V3 = """
#MainWindow {
    background-color: #101010;
}
#ControlBar QPushButton {
    background-color: transparent;
    border: none;
    padding: 15px;
    border-radius: 5px;
}
#ControlBar QPushButton:hover, #ControlBar QPushButton:checked {
    background-color: #282828;
}
#ControlBar QPushButton:disabled {
    background-color: transparent;
}
#PlaylistPanel { background-color: #181818; border-right: 1px solid #282828; }
#LibraryLabel { color: #FFFFFF; font-size: 20px; font-weight: bold; padding: 20px; background-color: #202020; margin-bottom: 10px; }
QListWidget { background-color: transparent; border: none; font-size: 14px; }
QListWidget::item { padding: 12px 20px; border-bottom: 1px solid #282828; color: #FFFFFF; }
QListWidget::item:hover { background-color: #282828; }
QListWidget::item:selected { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #007BFF, stop:1 #E040FB); color: #FFFFFF; font-weight: bold; }
QScrollBar:vertical { border: none; background: #181818; width: 8px; margin: 0px 0px 0px 0px; }
QScrollBar::handle:vertical { background: #535353; min-height: 20px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
#PlayerPanel { padding: 40px; }
#AlbumCover { border-radius: 15px; }
#SongTitleLabel { font-size: 48px; font-weight: bold; color: #FFFFFF; }
#SongArtistLabel { font-size: 24px; color: #CCCCCC; margin-bottom: 5px; }
#MatchInfoLabel { font-size: 14px; font-weight: bold; color: #0099FF; margin-bottom: 15px; }
#TimeLabel { color: #FFFFFF; font-size: 12px; }
QSlider::groove:horizontal { border: none; height: 4px; background: #404040; border-radius: 2px; }
QSlider::handle:horizontal { background: #FFFFFF; border: none; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }
QSlider::sub-page:horizontal { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #007BFF, stop:1 #E040FB); border-radius: 2px; }
#VolumeSlider { max-width: 120px; }
#PlayerControls QPushButton { background-color: transparent; border: none; }
#VolumeIcon { padding-right: 5px; }
"""


# -----------------------------------------------------------------------------
# 背景辉光效果 QLabel (与原代码相同)
# -----------------------------------------------------------------------------
class GlowLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.glow_color = QColor(0, 0, 0, 0)

    def setGlowColor(self, color):
        self.glow_color = color
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        gradient = QRadialGradient(self.rect().center(), self.width() / 2)
        glow_start = QColor(self.glow_color);
        glow_start.setAlpha(80)
        glow_end = QColor(self.glow_color);
        glow_end.setAlpha(0)
        gradient.setColorAt(0.4, glow_start);
        gradient.setColorAt(1, glow_end)
        painter.fillRect(self.rect(), QBrush(gradient))


# -----------------------------------------------------------------------------
# 文件处理后台工作线程 (与原代码相同)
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
                    song.getId(new=True);
                    song.read();
                    song.getFingerprints();
                    song.startInsertFingerprints()
            self.finished.emit("处理完成！音乐库已更新。")
        except Exception as e:
            self.finished.emit(f"处理出错: {e}")


# -----------------------------------------------------------------------------
# 实时识别后台工作线程 (修改版)
# -----------------------------------------------------------------------------
class LiveRecognizeWorker(QThread):
    status_update = pyqtSignal(str)
    found_song = pyqtSignal(dict)
    not_found = pyqtSignal(str)
    error = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, sample_rate=44100, record_seconds=7):
        super().__init__()
        self.sample_rate = sample_rate
        self.record_seconds = record_seconds
        self._is_running = True

    def run(self):
        if not SOUNDDEVICE_AVAILABLE:
            self.error.emit("音频库 (sounddevice) 未找到，无法进行实时识别。")
            return

        while self._is_running:
            try:
                # 1. 录制音频
                self.status_update.emit("正在聆听...")
                recording = sd.rec(int(self.record_seconds * self.sample_rate),
                                   samplerate=self.sample_rate, channels=1, dtype='int16')
                sd.wait()  # 等待录制完成

                if not self._is_running: break

                # 2. 保存到临时文件
                self.status_update.emit("正在处理...")
                with tempfile.NamedTemporaryFile(delete=False, suffix='.wav') as tmp_file:
                    temp_filepath = tmp_file.name
                write_wav(temp_filepath, self.sample_rate, recording)

                # 3. 进行识别
                song_to_recognize = Audio.initFromFile(temp_filepath)
                song_to_recognize.read()
                song_to_recognize.getFingerprints()
                result = song_to_recognize.recognize()

                # --- >>>>> 关键修改 1: 添加调试打印 <<<<< ---
                print(f"DEBUG: Recognition result = {result}")

                # 4. 清理临时文件
                os.remove(temp_filepath)

                if not self._is_running: break

                # 5. 发送结果
                # --- >>>>> 关键修改 2: 降低识别阈值 <<<<< ---
                if result and result.get("count", 0) > 1:  # 暂时将阈值降到1来测试
                    self.found_song.emit(result)
                    break  # 找到后停止
                else:
                    self.not_found.emit("未匹配到歌曲，将再次尝试...")
                    time.sleep(1)  # 短暂休息

            except sd.PortAudioError as e:
                self.error.emit(f"无法访问麦克风: {e}\n请检查麦克风权限和设备。")
                break
            except Exception as e:
                self.error.emit(f"发生未知错误: {e}")
                break

        self.finished.emit()

    def stop(self):
        self._is_running = False
        sd.stop()  # 立即停止任何正在进行的录音


# -----------------------------------------------------------------------------
# 主窗口 UI (与上一版本相同)
# -----------------------------------------------------------------------------
class SongRecognApp(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.ensure_library_path()
        self.player = QMediaPlayer()
        self.live_worker = None  # 初始化live worker为空
        self.initUI()
        self.load_library_to_list()

    def ensure_library_path(self):
        path = self.settings.get("library_path")
        if not path or not os.path.isdir(path):
            default_path = os.path.join(os.getcwd(), "MusicLibrary")
            os.makedirs(default_path, exist_ok=True)
            self.settings["library_path"] = default_path
            save_settings(self.settings)

    def create_icon_button(self, icon_path, object_name, tooltip):
        btn = QPushButton()
        btn.setIcon(QIcon(icon_path))
        btn.setIconSize(QSize(28, 28))
        btn.setObjectName(object_name)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.PointingHandCursor)
        return btn

    def initUI(self):
        self.setObjectName("MainWindow")
        self.setWindowTitle('SongRecogn Pro')
        self.setGeometry(100, 100, 1200, 750)
        self.setStyleSheet(MODERN_STYLESHEET_V3)

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- 1. 左侧图标工具栏 ---
        control_bar = QWidget()
        control_bar.setObjectName("ControlBar")
        control_bar.setFixedWidth(70)
        control_layout = QVBoxLayout(control_bar)
        control_layout.setContentsMargins(10, 10, 10, 10)
        control_layout.setAlignment(Qt.AlignTop)

        self.playlist_button = self.create_icon_button("icons/playlist.svg", "PlaylistButton", "音乐库")
        self.playlist_button.setCheckable(True)
        self.playlist_button.setChecked(True)
        self.add_file_button = self.create_icon_button("icons/add_file.svg", "AddFileButton", "添加单曲")
        self.add_dir_button = self.create_icon_button("icons/add_folder.svg", "AddFolderButton", "添加文件夹")
        self.scan_library_button = self.create_icon_button("icons/scan.svg", "ScanButton", "扫描/更新")
        self.recognize_button = self.create_icon_button("icons/recognize.svg", "RecognizeButton", "从文件识别")

        self.live_recognize_button = self.create_icon_button("icons/mic.svg", "LiveRecognizeButton", "实时识别")
        self.live_recognize_button.setCheckable(True)
        if not SOUNDDEVICE_AVAILABLE:
            self.live_recognize_button.setEnabled(False)
            self.live_recognize_button.setToolTip("实时识别不可用 (缺少依赖)")

        control_layout.addWidget(self.playlist_button)
        control_layout.addWidget(self.add_file_button)
        control_layout.addWidget(self.add_dir_button)
        control_layout.addWidget(self.scan_library_button)
        control_layout.addWidget(self.recognize_button)
        control_layout.addStretch()
        control_layout.addWidget(self.live_recognize_button)

        # --- 2. 音乐库侧边栏 (可动画) ---
        self.playlist_panel = QWidget();
        self.playlist_panel.setObjectName("PlaylistPanel");
        self.playlist_panel.setFixedWidth(300)
        playlist_layout = QVBoxLayout(self.playlist_panel);
        playlist_layout.setContentsMargins(0, 0, 0, 0);
        playlist_layout.setSpacing(0)
        library_label = QLabel("音乐库");
        library_label.setObjectName("LibraryLabel")
        self.song_list_widget = QListWidget();
        self.song_list_widget.itemClicked.connect(self.on_song_selected)
        playlist_layout.addWidget(library_label);
        playlist_layout.addWidget(self.song_list_widget)

        # --- 3. 主播放器界面 ---
        player_panel_container = QWidget()
        player_panel_layout = QHBoxLayout(player_panel_container);
        player_panel_layout.setContentsMargins(0, 0, 0, 0)
        self.glow_bg = GlowLabel();
        player_panel_layout.addWidget(self.glow_bg)
        player_panel = QWidget();
        player_panel.setObjectName("PlayerPanel");
        player_panel.setStyleSheet("background:transparent;")
        right_layout = QVBoxLayout(player_panel);
        right_layout.setSpacing(20);
        right_layout.setAlignment(Qt.AlignCenter)
        self.album_cover_label = QLabel();
        self.album_cover_label.setObjectName("AlbumCover");
        self.album_cover_label.setFixedSize(400, 400);
        self.album_cover_label.setScaledContents(True);
        self.album_cover_label.setAlignment(Qt.AlignCenter);
        self.album_cover_label.setText("专辑封面")
        shadow = QGraphicsDropShadowEffect(self);
        shadow.setBlurRadius(50);
        shadow.setColor(QColor(0, 0, 0, 120));
        shadow.setOffset(0, 10);
        self.album_cover_label.setGraphicsEffect(shadow)
        info_widget = QWidget();
        info_layout = QVBoxLayout(info_widget);
        info_layout.setContentsMargins(0, 0, 0, 0)
        self.song_title_label = QLabel("未选择歌曲");
        self.song_title_label.setObjectName("SongTitleLabel")
        self.song_artist_label = QLabel("请选择一首歌曲");
        self.song_artist_label.setObjectName("SongArtistLabel")
        self.match_info_label = QLabel("");
        self.match_info_label.setObjectName("MatchInfoLabel")
        info_layout.addWidget(self.song_title_label, 0, Qt.AlignBottom);
        info_layout.addWidget(self.song_artist_label, 0, Qt.AlignTop);
        info_layout.addWidget(self.match_info_label, 0, Qt.AlignTop)
        player_controls_widget = QWidget();
        player_controls_layout = QVBoxLayout(player_controls_widget);
        player_controls_layout.setSpacing(10)
        self.position_slider = QSlider(Qt.Horizontal)
        time_layout = QHBoxLayout();
        self.current_time_label = QLabel("00:00");
        self.current_time_label.setObjectName("TimeLabel");
        self.total_time_label = QLabel("00:00");
        self.total_time_label.setObjectName("TimeLabel");
        time_layout.addWidget(self.current_time_label);
        time_layout.addStretch();
        time_layout.addWidget(self.total_time_label)
        buttons_layout = QHBoxLayout();
        buttons_layout.setObjectName("PlayerControls");
        self.play_button = self.create_icon_button("icons/play.svg", "PlayButton", "播放");
        self.play_button.setIconSize(QSize(40, 40))
        volume_icon = QLabel();
        volume_icon.setPixmap(QIcon("icons/volume.svg").pixmap(QSize(22, 22)));
        volume_icon.setObjectName("VolumeIcon");
        self.volume_slider = QSlider(Qt.Horizontal);
        self.volume_slider.setObjectName("VolumeSlider");
        self.volume_slider.setValue(75)
        buttons_layout.addStretch();
        buttons_layout.addWidget(self.play_button);
        buttons_layout.addStretch();
        buttons_layout.addWidget(volume_icon);
        buttons_layout.addWidget(self.volume_slider)
        player_controls_layout.addWidget(self.position_slider);
        player_controls_layout.addLayout(time_layout);
        player_controls_layout.addLayout(buttons_layout)
        right_layout.addStretch(1);
        right_layout.addWidget(self.album_cover_label);
        right_layout.addWidget(info_widget);
        right_layout.addStretch(1);
        right_layout.addWidget(player_controls_widget)
        self.glow_bg.setLayout(right_layout)

        # --- 组装布局 ---
        main_layout.addWidget(control_bar)
        main_layout.addWidget(self.playlist_panel)
        main_layout.addWidget(player_panel_container, 1)

        # --- 连接信号 ---
        self.setup_connections()

        # 动画
        self.playlist_animation = QPropertyAnimation(self.playlist_panel, b"minimumWidth")
        self.playlist_animation.setDuration(300)
        self.playlist_animation.setEasingCurve(QEasingCurve.InOutCubic)

    def setup_connections(self):
        self.playlist_button.toggled.connect(self.toggle_playlist)
        self.add_file_button.clicked.connect(self.add_file)
        self.add_dir_button.clicked.connect(self.add_directory)
        self.scan_library_button.clicked.connect(self.scan_library)
        self.recognize_button.clicked.connect(self.recognize_song)
        self.live_recognize_button.toggled.connect(self.toggle_live_recognition)
        self.play_button.clicked.connect(self.play_music)
        self.position_slider.sliderMoved.connect(self.set_position)
        self.volume_slider.valueChanged.connect(self.player.setVolume)
        self.player.stateChanged.connect(self.update_play_button_state)
        self.player.positionChanged.connect(self.update_position)
        self.player.durationChanged.connect(self.update_duration)
        self.player.error.connect(self.handle_player_error)

    def toggle_playlist(self, checked):
        if checked:
            self.playlist_animation.setStartValue(0)
            self.playlist_animation.setEndValue(300)
        else:
            self.playlist_animation.setStartValue(300)
            self.playlist_animation.setEndValue(0)
        self.playlist_animation.start()

    def toggle_controls(self, enabled):
        is_live_recognizing = self.live_recognize_button.isChecked()
        self.playlist_button.setEnabled(enabled and not is_live_recognizing)
        self.add_file_button.setEnabled(enabled and not is_live_recognizing)
        self.add_dir_button.setEnabled(enabled and not is_live_recognizing)
        self.scan_library_button.setEnabled(enabled and not is_live_recognizing)
        self.recognize_button.setEnabled(enabled and not is_live_recognizing)
        if SOUNDDEVICE_AVAILABLE:
            self.live_recognize_button.setEnabled(enabled)

    def toggle_live_recognition(self, checked):
        if checked:
            self.reset_player()
            self.reset_display()
            self.live_worker = LiveRecognizeWorker()
            self.live_worker.status_update.connect(self.update_live_status)
            self.live_worker.found_song.connect(self.on_live_song_found)
            self.live_worker.not_found.connect(self.update_live_status)
            self.live_worker.error.connect(self.on_live_error)
            self.live_worker.finished.connect(self.on_live_recognition_finished)
            self.toggle_controls(False)
            self.live_recognize_button.setEnabled(True)
            self.live_recognize_button.setToolTip("停止实时识别")
            self.live_worker.start()
        else:
            if self.live_worker:
                self.live_worker.stop()
                self.live_recognize_button.setToolTip("正在停止...")
                self.live_recognize_button.setEnabled(False)

    def update_live_status(self, message):
        self.song_title_label.setText(message)
        self.song_artist_label.setText("")
        self.match_info_label.setText("")

    def on_live_song_found(self, result):
        self.live_recognize_button.setChecked(False)
        db_session = Audio.db()
        song_in_db = db_session.query(Songs).filter_by(id=result['id']).first()
        db_session.close()
        if not song_in_db:
            self.reset_display()
            self.update_live_status("识别成功，但数据库中无此歌曲详情。")
            return
        for i in range(self.song_list_widget.count()):
            item = self.song_list_widget.item(i)
            if item.data(Qt.UserRole) == song_in_db.filepath:
                self.song_list_widget.setCurrentItem(item)
                self.on_song_selected(item)
                self.match_info_label.setText(f"实时匹配成功 (置信度: {result['count']})")
                break

    def on_live_error(self, message):
        QMessageBox.critical(self, "实时识别错误", message)
        self.live_recognize_button.setChecked(False)

    def on_live_recognition_finished(self):
        self.live_worker = None
        self.toggle_controls(True)
        self.live_recognize_button.setToolTip("实时识别")
        if not self.song_list_widget.currentItem():
            self.reset_display()
        print("Live recognition finished.")

    def display_song_info(self, filepath):
        self.match_info_label.setText("")
        title, artist, image_data = "未知歌曲", "未知歌手", None
        filename = os.path.basename(filepath)
        try:
            if filepath.lower().endswith('.mp3'):
                try:
                    audio = EasyID3(filepath);
                    title = audio.get('title', [filename])[0];
                    artist = audio.get('artist', ['未知歌手'])[0]
                except HeaderNotFoundError:
                    pass
                audio_full = ID3(filepath);
                artwork = audio_full.getall('APIC:')
                if artwork: image_data = artwork[0].data
            elif filepath.lower().endswith('.m4a'):
                audio = M4A(filepath);
                title = audio.get('\xa9nam', [filename])[0];
                artist = audio.get('\xa9ART', ['未知歌手'])[0]
                if 'covr' in audio and audio['covr']: image_data = audio['covr'][0]
        except Exception as e:
            print(f"读取元数据失败 for {filepath}: {e}");
            title = filename
        self.song_title_label.setText(title);
        self.song_artist_label.setText(artist)
        if image_data:
            image = QImage.fromData(image_data)
            self.album_cover_label.setPixmap(QPixmap.fromImage(image))
            avg_color = self.get_average_color(image)
            self.glow_bg.setGlowColor(avg_color)
        else:
            self.album_cover_label.setText("无封面");
            self.album_cover_label.setPixmap(QPixmap());
            self.glow_bg.setGlowColor(QColor(0, 0, 0, 0))

    def get_average_color(self, img):
        img = img.scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return QColor(img.pixel(0, 0))

    def update_play_button_state(self, state):
        if state == QMediaPlayer.PlayingState:
            self.play_button.setIcon(QIcon("icons/pause.svg"))
        else:
            self.play_button.setIcon(QIcon("icons/play.svg"))

    def process_files(self, file_paths):
        self.toggle_controls(False)
        library_path = self.settings["library_path"]
        final_paths_to_process = []
        for path in file_paths:
            if os.path.normpath(os.path.dirname(path)) != os.path.normpath(library_path):
                try:
                    dest_path = os.path.join(library_path, os.path.basename(path))
                    if not os.path.exists(dest_path): shutil.copy(path, dest_path)
                    final_paths_to_process.append(dest_path)
                except Exception as e:
                    print(f"无法复制文件 {path}: {e}")
            else:
                final_paths_to_process.append(path)
        self.worker = ProcessSongsWorker(final_paths_to_process)
        self.worker.progress.connect(self.update_progress)
        self.worker.finished.connect(self.on_processing_finished)
        self.worker.start()

    def add_file(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "选择要添加的单曲", "", "音频文件 (*.mp3 *.m4a)");
        if file_path: self.process_files([file_path])

    def add_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "选择要添加的文件夹")
        if dir_path:
            paths_to_add = [os.path.join(r, f) for r, _, fs in os.walk(dir_path) for f in fs if
                            f.lower().endswith(('.mp3', '.m4a'))]
            if paths_to_add: self.process_files(paths_to_add)

    def scan_library(self):
        library_path = self.settings["library_path"]
        disk_songs = {os.path.join(r, f) for r, _, fs in os.walk(library_path) for f in fs if
                      f.lower().endswith(('.mp3', '.m4a'))}
        db_session = Audio.db();
        db_songs = {s.filepath for s in db_session.query(Songs.filepath).all()};
        db_session.close()
        new_songs = list(disk_songs - db_songs)
        if new_songs:
            self.process_files(new_songs)
        else:
            QMessageBox.information(self, "扫描完成", "音乐库已是最新。")

    def load_library_to_list(self):
        self.song_list_widget.clear();
        db_session = Audio.db()
        all_songs = db_session.query(Songs).order_by(Songs.name).all();
        db_session.close()
        for song in all_songs:
            item = QListWidgetItem(f"{song.name}");
            item.setData(Qt.UserRole, song.filepath);
            self.song_list_widget.addItem(item)

    def on_song_selected(self, item):
        self.live_recognize_button.setChecked(False)  # 选择歌曲时停止实时识别
        filepath = item.data(Qt.UserRole)
        self.reset_player()
        if filepath and os.path.exists(filepath):
            self.display_song_info(filepath)
            self.player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(filepath))))
            self.play_button.setEnabled(True)
        else:
            self.reset_display()

    def recognize_song(self):
        self.reset_player()
        file_path, _ = QFileDialog.getOpenFileName(self, "选择要识别的音频片段", "", "音频文件 (*.mp3 *.m4a)")
        if not file_path: return
        self.song_title_label.setText("正在识别...");
        self.song_artist_label.setText(os.path.basename(file_path));
        self.match_info_label.setText("");
        self.album_cover_label.setPixmap(QPixmap());
        self.glow_bg.setGlowColor(QColor(0, 0, 0, 0))
        self.toggle_controls(False);
        QApplication.processEvents()
        song_to_recognize = Audio.initFromFile(file_path);
        song_to_recognize.read();
        song_to_recognize.getFingerprints();
        result = song_to_recognize.recognize()
        self.toggle_controls(True)
        if result and result.get("count", 0) > 0:
            db_session = Audio.db();
            song_in_db = db_session.query(Songs).filter_by(id=result['id']).first();
            db_session.close()
            if not song_in_db:
                self.reset_display();
                QMessageBox.warning(self, "识别错误", "识别成功，但无法在数据库中找到歌曲详情。");
                return
            found = False
            for i in range(self.song_list_widget.count()):
                item = self.song_list_widget.item(i)
                if item.data(Qt.UserRole) == song_in_db.filepath:
                    self.song_list_widget.setCurrentItem(item);
                    self.on_song_selected(item);
                    self.match_info_label.setText(f"匹配成功 (置信度: {result['count']})");
                    found = True;
                    break
            if not found:
                self.reset_display();
                QMessageBox.warning(self, "列表错误", "歌曲存在于数据库，但未在列表中找到，请尝试扫描更新。")
        else:
            self.reset_display();
            QMessageBox.warning(self, "识别失败", "数据库中没有匹配的歌曲。")

    def update_progress(self, current, total, filename):
        print(f"正在处理 ({current}/{total}): {filename}")

    def on_processing_finished(self, message):
        self.toggle_controls(True)
        QMessageBox.information(self, "处理完成", message)
        self.load_library_to_list()

    def reset_display(self):
        self.song_title_label.setText("未选择歌曲");
        self.song_artist_label.setText("请选择一首歌曲");
        self.match_info_label.setText("");
        self.album_cover_label.setText("专辑封面");
        self.album_cover_label.setPixmap(QPixmap());
        self.glow_bg.setGlowColor(QColor(0, 0, 0, 0));
        self.current_time_label.setText("00:00");
        self.total_time_label.setText("00:00");
        self.position_slider.setValue(0)

    def reset_player(self):
        self.player.stop();
        self.play_button.setEnabled(False);
        self.reset_display()

    def play_music(self):
        if self.player.mediaStatus() == QMediaPlayer.NoMedia: return
        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def update_position(self, position):
        if not self.position_slider.isSliderDown(): self.position_slider.setValue(position)
        self.current_time_label.setText(f"{position // 60000:02d}:{position // 1000 % 60:02d}")

    def update_duration(self, duration):
        self.position_slider.setRange(0, duration);
        self.total_time_label.setText(f"{duration // 60000:02d}:{duration // 1000 % 60:02d}")

    def set_position(self, position):
        self.player.setPosition(position)

    def set_volume(self, volume):
        self.player.setVolume(volume)

    def handle_player_error(self):
        error_string = self.player.errorString()
        if error_string:
            QMessageBox.critical(self, "播放器错误", f"播放时发生错误: {error_string}");
            self.reset_player()


if __name__ == '__main__':
    # --- 创建图标文件夹和SVG文件 ---
    if not os.path.exists("icons"): os.makedirs("icons")
    icon_data = {
        "playlist.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
        "add_file.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><line x1="9" y1="15" x2="15" y2="15"/></svg>',
        "add_folder.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/><line x1="12" y1="11" x2="12" y2="17"/><line x1="9" y1="14" x2="15" y2="14"/></svg>',
        "scan.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 4v6h6"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>',
        "recognize.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 12c-2.76 0-5 2.24-5 5s2.24 5 5 5 5-2.24 5-5-2.24-5-5-5z"/><path d="M12 2a4 4 0 0 0-4 4v4a4 4 0 1 0 8 0V6a4 4 0 0 0-4-4z"/><path d="M12 12v10"/></svg>',
        "play.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>',
        "pause.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>',
        "volume.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon><path d="M19.07 4.93a10 10 0 0 1 0 14.14M15.54 8.46a5 5 0 0 1 0 7.07"></path></svg>',
        "mic.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"></path><path d="M19 10v2a7 7 0 0 1-14 0v-2"></path><line x1="12" y1="19" x2="12" y2="23"></line><line x1="8" y1="23" x2="16" y2="23"></line></svg>',
    }
    for name, content in icon_data.items():
        with open(os.path.join("icons", name), "w") as f:
            f.write(content)

    app = QApplication(sys.argv)
    ex = SongRecognApp()
    ex.show()
    sys.exit(app.exec_())