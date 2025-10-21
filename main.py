#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Requirements:
 pip install openai-whisper deep-translator edge-tts gtts pydub noisereduce soundfile numpy librosa tqdm moviepy ffmpeg-python opencv-python scikit-learn
 pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
 pip install transformers sentencepiece
"""

import os
import re
import sys
import math
import shutil
import asyncio
import tempfile
import threading
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, scrolledtext
import gc
import time
from datetime import datetime, timedelta
import tech_terms as tt
from deep_translator import GoogleTranslator
import whisper
import edge_tts
from gtts import gTTS
from pydub import AudioSegment, effects
import noisereduce as nr
import soundfile as sf
import numpy as np
import librosa
from tqdm import tqdm

try:
    import torch
    TORCH_AVAILABLE = True
    CUDA_AVAILABLE = torch.cuda.is_available()
    if CUDA_AVAILABLE:
        torch.backends.cudnn.benchmark = True
        torch.backends.cuda.matmul.allow_tf32 = True
except Exception:
    TORCH_AVAILABLE = False
    CUDA_AVAILABLE = False

# -------------------------
# ENHANCED TECH TERMS (Comprehensive coding terminology)
# -------------------------
# -------------------------
# ENHANCED TECH TERMS (Comprehensive coding terminology)
# -------------------------
# -------------------------
# ENHANCED TECH TERMS (Comprehensive coding terminology)
# -------------------------
TECH_TERMS = tt.TECH_TERMS

# -------------------------
# Utilities
# -------------------------
def check_ffmpeg():
    return shutil.which("ffmpeg") is not None

def run_cmd_quiet(cmd):
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

def ffprobe_duration(path):
    try:
        p = subprocess.run(
            ["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True
        )
        return float(p.stdout.strip())
    except Exception:
        return 0.0

def format_timestamp(seconds):
    millis = int((seconds - int(seconds)) * 1000)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"

def mark_tech_terms(text):
    """Enhanced tech term detection with word boundary protection"""
    for k in TECH_TERMS.keys():
        # Use word boundaries and case-insensitive matching
        pattern = re.compile(rf'\b{re.escape(k)}\b', flags=re.IGNORECASE)
        text = pattern.sub(f"@@{k}@@", text)
    return text

def unmark_tech_terms(text):
    """Restore tech terms after translation"""
    for k, v in TECH_TERMS.items():
        text = text.replace(f"@@{k}@@", v)
    return text

def detect_silence_segments(audio_path, min_silence_len=700, silence_thresh=-40):
    """Detect silence segments for natural speech breaks"""
    try:
        from pydub.silence import detect_nonsilent
        audio = AudioSegment.from_file(audio_path)
        nonsilent_ranges = detect_nonsilent(audio, min_silence_len=min_silence_len, silence_thresh=silence_thresh)
        return nonsilent_ranges
    except:
        return []

# -------------------------
# Enhanced Logger
# -------------------------
class EnhancedLogger:
    """Thread-safe logger with timestamps and progress tracking"""
    def __init__(self, log_widget):
        self.log_widget = log_widget
        self.start_time = None
        self.last_update = time.time()
        
    def log(self, message, level="INFO"):
        timestamp = datetime.now().strftime("%H:%M:%S")
        prefix = {
            "INFO": "ℹ️",
            "SUCCESS": "✅",
            "WARNING": "⚠️",
            "ERROR": "❌",
            "PROGRESS": "📊",
            "DEBUG": "🔍"
        }.get(level, "•")
        
        formatted = f"[{timestamp}] {prefix} {message}"
        self.log_widget.insert(tk.END, formatted + "\n")
        self.log_widget.see(tk.END)
        self.log_widget.update_idletasks()
        
    def start_timer(self):
        self.start_time = time.time()
        
    def get_elapsed(self):
        if self.start_time:
            elapsed = time.time() - self.start_time
            return str(timedelta(seconds=int(elapsed)))
        return "00:00:00"

# -------------------------
# GUI Application
# -------------------------
class ProVideoTranslatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🎬 PRO Video Translator V2 — Enhanced (By Nguyễn Ngọc Thạch)")
        self.root.geometry("1100x900")
        self.root.minsize(1000,800)

        self.input_file = tk.StringVar()
        self.output_file = tk.StringVar()
        self.is_processing = False
        self.whisper_model = None
        self.logger = None

        self._build_ui()
        self.logger.log(f"Torch: {TORCH_AVAILABLE}, CUDA: {CUDA_AVAILABLE}")
        if CUDA_AVAILABLE:
            self.logger.log(f"GPU: {torch.cuda.get_device_name(0)}", "SUCCESS")
            self.logger.log(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} GB", "SUCCESS")

    def _build_ui(self):
        container = ttk.Frame(self.root, padding=12)
        container.grid(row=0, column=0, sticky=(tk.W,tk.E,tk.N,tk.S))

        title = tk.Label(container, text="🎬 PRO Video Translator V2 — Enhanced Edition", font=("Arial", 18, "bold"), fg="#2c3e50")
        title.grid(row=0, column=0, columnspan=3, pady=(0,8))

        # Input
        input_frame = ttk.LabelFrame(container, text="📁 Video Input", padding=8)
        input_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W,tk.E), pady=6)
        ttk.Entry(input_frame, textvariable=self.input_file, width=90).grid(row=0, column=0, padx=6, pady=6)
        ttk.Button(input_frame, text="Chọn Video", command=self.select_input_file).grid(row=0, column=1, padx=6)

        # Output
        output_frame = ttk.LabelFrame(container, text="💾 Video Output", padding=8)
        output_frame.grid(row=2, column=0, columnspan=3, sticky=(tk.W,tk.E), pady=6)
        ttk.Entry(output_frame, textvariable=self.output_file, width=90).grid(row=0, column=0, padx=6, pady=6)
        ttk.Button(output_frame, text="Chọn Đích", command=self.select_output_file).grid(row=0, column=1, padx=6)

        # Options
        options = ttk.LabelFrame(container, text="⚙️ Tùy chọn nâng cao", padding=10)
        options.grid(row=3, column=0, columnspan=3, sticky=(tk.W,tk.E), pady=6)

        # TTS engine
        ttk.Label(options, text="TTS Engine:").grid(row=0, column=0, sticky=tk.W)
        self.voice_engine = tk.StringVar(value="edge")
        ttk.Radiobutton(options, text="Edge TTS (khuyến nghị)", variable=self.voice_engine, value="edge").grid(row=0, column=1, sticky=tk.W)
        ttk.Radiobutton(options, text="Google TTS", variable=self.voice_engine, value="google").grid(row=0, column=2, sticky=tk.W)

        # Voice gender
        ttk.Label(options, text="Giọng đọc:").grid(row=1, column=0, sticky=tk.W)
        self.voice_gender = tk.StringVar(value="female")
        ttk.Radiobutton(options, text="👩 Nữ (HoaiMy)", variable=self.voice_gender, value="female").grid(row=1, column=1, sticky=tk.W)
        ttk.Radiobutton(options, text="👨 Nam (NamMinh)", variable=self.voice_gender, value="male").grid(row=1, column=2, sticky=tk.W)

        # Speed
        ttk.Label(options, text="Tốc độ TTS:").grid(row=2, column=0, sticky=tk.W)
        self.tts_speed = tk.DoubleVar(value=1.0)
        sp = ttk.Scale(options, from_=0.8, to=1.4, variable=self.tts_speed, orient=tk.HORIZONTAL, length=280)
        sp.grid(row=2, column=1, columnspan=2, sticky=tk.W)
        self.speed_label = ttk.Label(options, text="1.00x")
        self.speed_label.grid(row=2, column=3, sticky=tk.W)
        sp.config(command=lambda v: self.speed_label.config(text=f"{float(v):.2f}x"))

        # Whisper model (Enhanced)
        ttk.Label(options, text="Whisper Model:").grid(row=3, column=0, sticky=tk.W)
        self.whisper_model_size = tk.StringVar(value="medium")
        ttk.Radiobutton(options, text="Small (nhanh)", variable=self.whisper_model_size, value="small").grid(row=3, column=1, sticky=tk.W)
        ttk.Radiobutton(options, text="Medium (cân bằng)", variable=self.whisper_model_size, value="medium").grid(row=3, column=2, sticky=tk.W)
        ttk.Radiobutton(options, text="Large-v3 (chính xác nhất)", variable=self.whisper_model_size, value="large-v3").grid(row=4, column=1, columnspan=2, sticky=tk.W)

        # Audio processing
        self.noise_reduction = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="Giảm noise", variable=self.noise_reduction).grid(row=5, column=0, sticky=tk.W)
        self.normalize_audio = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="Chuẩn hóa âm lượng", variable=self.normalize_audio).grid(row=5, column=1, sticky=tk.W)
        self.add_echo = tk.BooleanVar(value=False)
        ttk.Checkbutton(options, text="Thêm echo nhẹ", variable=self.add_echo).grid(row=5, column=2, sticky=tk.W)

        # Background music
        self.keep_original_audio = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="Giữ nhạc nền (mix)", variable=self.keep_original_audio).grid(row=6, column=0, sticky=tk.W)
        ttk.Label(options, text="Volume nền:").grid(row=6, column=1, sticky=tk.E)
        self.bg_music_volume = tk.DoubleVar(value=0.20)
        ttk.Scale(options, from_=0.0, to=1.0, variable=self.bg_music_volume, orient=tk.HORIZONTAL, length=180).grid(row=6, column=2, sticky=tk.W)

        # Quality
        ttk.Label(options, text="Quality:").grid(row=7, column=0, sticky=tk.W)
        self.quality_preset = tk.StringVar(value="preserve")
        ttk.Radiobutton(options, text="Giữ nguyên (copy)", variable=self.quality_preset, value="preserve").grid(row=7, column=1, sticky=tk.W)
        ttk.Radiobutton(options, text="1080p (re-encode)", variable=self.quality_preset, value="1080p").grid(row=7, column=2, sticky=tk.W)

        # Advanced options
        self.add_subtitle = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="Phụ đề tiếng Việt", variable=self.add_subtitle).grid(row=8, column=0, sticky=tk.W)
        self.save_transcript = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="Lưu transcript", variable=self.save_transcript).grid(row=8, column=1, sticky=tk.W)
        self.enable_timestretch = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="⚡ Smart time-stretch", variable=self.enable_timestretch).grid(row=8, column=2, sticky=tk.W)

        # NEW: Tech term preservation
        self.preserve_tech_terms = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="🔧 Giữ thuật ngữ code", variable=self.preserve_tech_terms).grid(row=9, column=0, sticky=tk.W)
        self.smart_pause_detection = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text="🎯 Phát hiện khoảng lặng", variable=self.smart_pause_detection).grid(row=9, column=1, sticky=tk.W)

        # Process button
        self.process_btn = tk.Button(container, text="🚀 BẮT ĐẦU XỬ LÝ", command=self.start_processing,
                                     font=("Arial", 13, "bold"), bg="#27ae60", fg="white", height=2)
        self.process_btn.grid(row=4, column=0, columnspan=3, pady=10, sticky=(tk.W,tk.E))

        # Progress
        progress_frame = ttk.LabelFrame(container, text="📈 Tiến trình xử lý", padding=10)
        progress_frame.grid(row=5, column=0, columnspan=3, sticky=(tk.W,tk.E), pady=6)
        
        self.progress_label = ttk.Label(progress_frame, text="Sẵn sàng xử lý", font=("Arial", 10, "bold"))
        self.progress_label.grid(row=0, column=0, sticky=tk.W, pady=2)
        
        self.progress_bar = ttk.Progressbar(progress_frame, mode='determinate', length=1000)
        self.progress_bar.grid(row=1, column=0, pady=6, sticky=(tk.W,tk.E))
        
        self.eta_label = ttk.Label(progress_frame, text="", font=("Arial",9), foreground="blue")
        self.eta_label.grid(row=2, column=0, sticky=tk.W)
        
        self.time_label = ttk.Label(progress_frame, text="Thời gian: 00:00:00", font=("Arial",9), foreground="green")
        self.time_label.grid(row=2, column=0, sticky=tk.E)

        # Enhanced Log
        log_frame = ttk.LabelFrame(container, text="📋 Log chi tiết", padding=8)
        log_frame.grid(row=6, column=0, columnspan=3, sticky=(tk.W,tk.E,tk.N,tk.S), pady=6)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=14, width=120, wrap=tk.WORD, font=("Consolas",9))
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
        # Initialize logger
        self.logger = EnhancedLogger(self.log_text)
        
        self.logger.log("="*100)
        self.logger.log("PRO Video Translator V2 - Enhanced Edition", "SUCCESS")
        self.logger.log("Ready for processing with advanced AI optimizations", "INFO")
        self.logger.log("="*100)

    def update_progress(self, message: str, percent: int=0, eta: str=""):
        self.progress_label.config(text=message)
        self.progress_bar['value'] = percent
        if eta:
            self.eta_label.config(text=f"⏱️ {eta}")
        else:
            self.eta_label.config(text="")
        
        # Update elapsed time
        if self.logger:
            elapsed = self.logger.get_elapsed()
            self.time_label.config(text=f"⏱️ Thời gian: {elapsed}")
        
        self.logger.log(f"[{percent}%] {message}", "PROGRESS")

    def select_input_file(self):
        filename = filedialog.askopenfilename(
            title="Chọn video", 
            filetypes=[("Video files","*.mp4 *.mkv *.mov *.avi *.webm *.flv"), ("All files","*.*")]
        )
        if filename:
            self.input_file.set(filename)
            base = os.path.splitext(filename)[0]
            self.output_file.set(base + "_VI_V2.mp4")
            self.logger.log(f"Selected input: {os.path.basename(filename)}", "SUCCESS")

    def select_output_file(self):
        filename = filedialog.asksaveasfilename(
            title="Lưu video", 
            defaultextension=".mp4", 
            filetypes=[("MP4","*.mp4"),("MKV","*.mkv"),("All","*.*")]
        )
        if filename:
            self.output_file.set(filename)
            self.logger.log(f"Output path: {os.path.basename(filename)}", "SUCCESS")

    def start_processing(self):
        if not self.input_file.get():
            messagebox.showerror("Lỗi", "Vui lòng chọn file input!")
            return
        if not self.output_file.get():
            messagebox.showerror("Lỗi", "Vui lòng chọn đường dẫn output!")
            return
        if not check_ffmpeg():
            messagebox.showerror("Thiếu FFmpeg", "Vui lòng cài ffmpeg vào PATH!")
            return
        if self.is_processing:
            messagebox.showwarning("Đang xử lý", "Vui lòng đợi quá trình hiện tại hoàn thành!")
            return

        t = threading.Thread(target=self._process_pipeline)
        t.daemon = True
        t.start()

    def _process_pipeline(self):
        self.is_processing = True
        self.process_btn.config(state=tk.DISABLED, bg="gray")
        self.logger.start_timer()
        
        try:
            inp = self.input_file.get()
            out = self.output_file.get()
            base = os.path.splitext(inp)[0]
            tmpdir = os.path.join(base + "_tmp_v2")
            os.makedirs(tmpdir, exist_ok=True)

            self.logger.log("="*100, "INFO")
            self.logger.log("STARTING PROCESSING PIPELINE", "INFO")
            self.logger.log("="*100, "INFO")

            # Check video info
            self.update_progress("🔍 Phân tích video...", 2)
            res = self._get_video_resolution(inp)
            duration = ffprobe_duration(inp)
            if res:
                w, h = res
                self.logger.log(f"Video resolution: {w}x{h}", "INFO")
            if duration:
                self.logger.log(f"Video duration: {duration:.2f}s ({duration/60:.1f} minutes)", "INFO")

            # Step 1: Extract audio
            self.update_progress("🎵 Đang tách audio từ video...", 5, "~20s")
            extracted_wav = os.path.join(tmpdir, "extracted.wav")
            self._extract_audio(inp, extracted_wav)

            # Step 2: Noise reduction
            audio_for_transcribe = extracted_wav
            if self.noise_reduction.get():
                self.update_progress("🔊 Đang giảm nhiễu audio...", 10, "~1-2 phút")
                cleaned = os.path.join(tmpdir, "cleaned.wav")
                self._reduce_noise(extracted_wav, cleaned)
                audio_for_transcribe = cleaned
            else:
                self.logger.log("Skipped noise reduction (disabled)", "INFO")

            # Step 3: Detect silence (NEW)
            silence_ranges = []
            if self.smart_pause_detection.get():
                self.update_progress("🎯 Phát hiện khoảng lặng...", 15)
                silence_ranges = detect_silence_segments(audio_for_transcribe)
                self.logger.log(f"Detected {len(silence_ranges)} speech segments", "SUCCESS")

            # Step 4: Transcribe with enhanced Whisper
            self.update_progress("🤖 Whisper đang nhận diện giọng nói...", 25, "~3-10 phút (tùy GPU)")
            transcript_en, segments = self._transcribe_whisper_optimized(audio_for_transcribe)
            self.logger.log(f"Transcribed {len(segments)} segments", "SUCCESS")

            if self.save_transcript.get():
                with open(os.path.join(tmpdir, "transcript_EN.txt"), "w", encoding="utf-8") as f:
                    f.write(transcript_en)
                self.logger.log("Saved English transcript", "SUCCESS")

            # Clear CUDA cache
            if CUDA_AVAILABLE:
                torch.cuda.empty_cache()
                gc.collect()
                self.logger.log("Cleared GPU cache", "DEBUG")

            # Step 5: Translate with tech term preservation
            self.update_progress("🌐 Đang dịch EN → VI (giữ thuật ngữ)...", 45, "~2-5 phút")
            segments_vi = self._translate_segments_enhanced(segments)
            self.logger.log(f"Translated {len(segments_vi)} segments", "SUCCESS")
            
            if self.save_transcript.get():
                with open(os.path.join(tmpdir, "transcript_VI.txt"), "w", encoding="utf-8") as f:
                    f.write("\n".join([s['text_vi'] for s in segments_vi]))
                self.logger.log("Saved Vietnamese transcript", "SUCCESS")

            # Step 6: Generate TTS with smart timing
            self.update_progress("🗣️ Tạo giọng đọc với timing thông minh...", 60, "~5-10 phút")
            tts_full = os.path.join(tmpdir, "voice_full.mp3")
            total_duration = duration or max((s['end'] for s in segments_vi), default=0.0)
            self._build_tts_track_enhanced(segments_vi, tts_full, total_duration, tmpdir, silence_ranges)

            # Step 7: Audio processing
            self.update_progress("🎚️ Xử lý âm thanh nâng cao...", 74)
            processed_audio = os.path.join(tmpdir, "processed.mp3")
            self._process_audio(tts_full, processed_audio)

            # Step 8: Mix with background
            self.update_progress("🎼 Mix giọng đọc + nhạc nền...", 82)
            final_audio = os.path.join(tmpdir, "final_audio.mp3")
            if self.keep_original_audio.get():
                orig_for_mix = os.path.join(tmpdir, "orig_for_mix.wav")
                self._extract_audio(inp, orig_for_mix)
                self._mix_audio(orig_for_mix, processed_audio, final_audio)
            else:
                shutil.copy(processed_audio, final_audio)
                self.logger.log("Skipped background music (disabled)", "INFO")

            # Step 9: Create SRT
            srt_vi = os.path.join(tmpdir, "subs_vi.srt")
            if self.add_subtitle.get():
                self.update_progress("📝 Tạo phụ đề...", 88)
                self._create_vi_srt(segments_vi, srt_vi)

            # Step 10: Merge video
            self.update_progress("🎬 Đang ghép video cuối cùng...", 92, "~2-5 phút")
            if self.quality_preset.get() == "preserve":
                cmd = ["ffmpeg","-y","-i", inp, "-i", final_audio, "-c:v","copy", "-map","0:v:0", "-map","1:a:0", "-shortest", out]
                run_cmd_quiet(cmd)
                if self.add_subtitle.get():
                    try:
                        shutil.copy(srt_vi, os.path.splitext(out)[0] + ".srt")
                        self.logger.log("Copied subtitle file to output", "SUCCESS")
                    except:
                        pass
            else:
                tmp_out = out + ".tmp.mp4"
                cmd = ["ffmpeg","-y","-i", inp, "-i", final_audio, "-vf", "scale=1920:-2", "-c:v", "libx264", "-preset", "fast", "-map", "0:v:0", "-map", "1:a:0", "-shortest", tmp_out]
                run_cmd_quiet(cmd)
                watermark = "© Nguyễn Ngọc Thạch"
                cmd2 = ["ffmpeg","-y","-i", tmp_out, "-vf", f"drawtext=text='{watermark}':fontcolor=white:fontsize=24:box=1:boxcolor=black@0.4:x=w-tw-10:y=h-th-10", "-c:a","copy", out]
                run_cmd_quiet(cmd2)
                try:
                    os.remove(tmp_out)
                except:
                    pass
                if self.add_subtitle.get():
                    try:
                        shutil.copy(srt_vi, os.path.splitext(out)[0] + ".srt")
                        self.logger.log("Copied subtitle file to output", "SUCCESS")
                    except:
                        pass

            # Cleanup temporary files
            self.logger.log("Cleaning up temporary files...", "INFO")
            for f in [extracted_wav, tts_full, processed_audio]:
                try:
                    if os.path.exists(f):
                        os.remove(f)
                except:
                    pass

            # Final success
            self.update_progress("✅ Hoàn thành xuất sắc!", 100)
            elapsed = self.logger.get_elapsed()
            self.logger.log("="*100, "SUCCESS")
            self.logger.log(f"🎉 PROCESSING COMPLETED in {elapsed}", "SUCCESS")
            self.logger.log(f"📁 Output: {out}", "SUCCESS")
            self.logger.log("="*100, "SUCCESS")
            
            messagebox.showinfo("Hoàn thành", f"Video đã được xử lý thành công!\n\n⏱️ Thời gian: {elapsed}\n📁 File: {os.path.basename(out)}")

        except Exception as e:
            self.logger.log(f"CRITICAL ERROR: {str(e)}", "ERROR")
            import traceback
            self.logger.log(traceback.format_exc(), "ERROR")
            messagebox.showerror("Lỗi xử lý", f"Đã xảy ra lỗi:\n{str(e)}")
        finally:
            self.is_processing = False
            self.process_btn.config(state=tk.NORMAL, bg="#27ae60")

    # -------------------------
    # Enhanced Processing Methods
    # -------------------------
    def _get_video_resolution(self, path):
        try:
            p = subprocess.run(
                ["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=width,height","-of","csv=p=0", path], 
                capture_output=True, text=True
            )
            out = p.stdout.strip()
            if out:
                w,h = out.split(",")
                return int(w), int(h)
        except:
            pass
        return None

    def _extract_audio(self, video, out_wav):
        self.logger.log(f"Extracting audio: {os.path.basename(video)}", "INFO")
        cmd = ["ffmpeg","-y","-i", video, "-vn", "-ac", "2", "-ar", "44100", out_wav]
        run_cmd_quiet(cmd)
        self.logger.log(f"Audio extracted: {os.path.basename(out_wav)}", "SUCCESS")

    def _reduce_noise(self, input_wav, output_wav):
        try:
            self.logger.log("Starting noise reduction...", "INFO")
            y, sr = librosa.load(input_wav, sr=None)
            noise_len = int(min(len(y), int(sr * 0.5)))
            noise_sample = y[:noise_len] if noise_len > 0 else None
            reduced = nr.reduce_noise(y=y, sr=sr, y_noise=noise_sample, verbose=False)
            sf.write(output_wav, reduced, sr)
            self.logger.log("Noise reduction completed", "SUCCESS")
        except Exception as e:
            shutil.copy(input_wav, output_wav)
            self.logger.log(f"Noise reduction failed, using original: {e}", "WARNING")

    def _transcribe_whisper_optimized(self, audio_path):
        """Enhanced Whisper with large-v3 support and optimizations"""
        if self.whisper_model is None:
            self.logger.log("Loading Whisper model...", "INFO")
            model_size = self.whisper_model_size.get()
            
            if CUDA_AVAILABLE:
                self.whisper_model = whisper.load_model(model_size, device="cuda")
                self.logger.log(f"Whisper '{model_size}' loaded on CUDA with FP16", "SUCCESS")
            else:
                self.whisper_model = whisper.load_model(model_size)
                self.logger.log(f"Whisper '{model_size}' loaded on CPU", "SUCCESS")

        # Optimized transcription settings
        options = {
            "verbose": False,
            "language": "en",
            "task": "transcribe",
            "temperature": 0.0,  # Deterministic for consistency
            "best_of": 5,  # Better quality
            "beam_size": 5,  # Better accuracy
        }
        
        if CUDA_AVAILABLE:
            options["fp16"] = True
        
        self.logger.log("Starting Whisper transcription...", "INFO")
        start_time = time.time()
        
        res = self.whisper_model.transcribe(audio_path, **options)
        
        elapsed = time.time() - start_time
        self.logger.log(f"Transcription completed in {elapsed:.2f}s", "SUCCESS")
        
        text = res.get("text", "")
        segments = []
        for seg in res.get("segments", []):
            segments.append({
                "start": seg["start"], 
                "end": seg["end"], 
                "text": seg["text"].strip()
            })
        
        self.logger.log(f"Extracted {len(segments)} segments from transcription", "INFO")
        return text, segments

    def _translate_segments_enhanced(self, segments):
        """Enhanced translation with tech term preservation"""
        segments_vi = []
        batch_size = 30
        preserve_tech = self.preserve_tech_terms.get()
        
        total = len(segments)
        self.logger.log(f"Translating {total} segments (preserve tech terms: {preserve_tech})", "INFO")
        
        for i in range(0, total, batch_size):
            batch = segments[i:i+batch_size]
            
            for idx, seg in enumerate(batch):
                s_text = seg['text']
                
                # Mark tech terms before translation
                if preserve_tech:
                    marked = mark_tech_terms(s_text)
                else:
                    marked = s_text
                
                try:
                    vi = GoogleTranslator(source='auto', target='vi').translate(marked)
                    
                    # Restore tech terms after translation
                    if preserve_tech:
                        vi = unmark_tech_terms(vi)
                    
                except Exception as e:
                    self.logger.log(f"Translation error at segment {i+idx}: {e}", "WARNING")
                    vi = marked
                
                segments_vi.append({
                    "start": seg['start'], 
                    "end": seg['end'], 
                    "text_vi": vi,
                    "text_en": s_text  # Keep original for reference
                })
            
            # Progress logging
            progress = min(i + batch_size, total)
            if progress % 100 == 0 or progress == total:
                self.logger.log(f"Translated {progress}/{total} segments", "PROGRESS")
            
            # Periodic cleanup
            if i % 200 == 0 and i > 0:
                gc.collect()

        self.logger.log("Translation completed", "SUCCESS")
        return segments_vi

    def _edge_voice_name(self, gender):
        """Voice selection"""
        if gender == "male":
            return "vi-VN-NamMinhNeural"
        else:
            return "vi-VN-HoaiMyNeural"

    def _build_tts_track_enhanced(self, segments_vi, out_file, total_duration, tmpdir, silence_ranges):
        """
        Enhanced TTS V3 - ZERO OVERLAP, NO CUTTING
        Chiến lược: Voice sau ĐỢI voice trước đọc xong, KHÔNG BAO GIỜ cắt ngang
        """
        self.logger.log("Building TTS track with ZERO OVERLAP (NO CUTTING)...", "INFO")
        
        total_ms = int(math.ceil(total_duration * 1000)) if total_duration > 0 else max((int(s['end']*1000)+5000 for s in segments_vi), default=10000)
        # Extend base track để đủ chỗ nếu voice tràn ra
        base = AudioSegment.silent(duration=total_ms + 30000)  # +30s buffer
        tmp_files = []
        
        enable_stretch = self.enable_timestretch.get()
        base_speed = self.tts_speed.get()
        
        # Track thực tế voice kết thúc ở đâu
        last_voice_end_ms = 0
        placements = []
        stats = {
            "on_time": 0,      # Đúng giờ
            "delayed": 0,      # Bị trễ (đợi voice trước)
            "speedup": 0,      # Tăng tốc để fit
            "natural": 0,      # Giữ nguyên tốc độ tự nhiên
            "total_delay_ms": 0
        }
        
        total_segs = len(segments_vi)
        self.logger.log(f"Processing {total_segs} segments with NO OVERLAP policy...", "INFO")
        
        for idx, seg in enumerate(segments_vi, start=1):
            txt = seg.get('text_vi', '').strip()
            if not txt:
                continue
            
            tts_path = os.path.join(tmpdir, f"tts_{idx}.mp3")
            tmp_files.append(tts_path)
            
            try:
                # ==========================================
                # STEP 1: Generate TTS
                # ==========================================
                if self.voice_engine.get() == "edge":
                    async def _save():
                        voice = self._edge_voice_name(self.voice_gender.get())
                        rate_str = f"{int((base_speed - 1.0) * 100):+d}%"
                        comm = edge_tts.Communicate(txt, voice, rate=rate_str)
                        await comm.save(tts_path)
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    loop.run_until_complete(_save())
                    loop.close()
                else:
                    tld = 'com.vn'
                    gTTS(text=txt, lang='vi', tld=tld).save(tts_path)
                
                # Load and normalize
                aud = AudioSegment.from_file(tts_path)
                aud = effects.normalize(aud)
                original_tts_duration = len(aud)
                
                # ==========================================
                # STEP 2: Calculate timing
                # ==========================================
                ideal_start_ms = int(seg['start'] * 1000)
                ideal_end_ms = int(seg['end'] * 1000)
                segment_duration_ms = ideal_end_ms - ideal_start_ms
                
                # Next segment start (if exists)
                next_segment_start_ms = None
                if idx < total_segs:
                    next_segment_start_ms = int(segments_vi[idx]['start'] * 1000)
                
                # ==========================================
                # STEP 3: Determine ACTUAL start position
                # RULE: Voice KHÔNG BAO GIỜ bắt đầu khi voice trước chưa xong
                # ==========================================
                MIN_GAP_MS = 250  # Khoảng lặng tối thiểu giữa 2 voice
                
                # Actual start = max(ideal_start, last_voice_end + gap)
                actual_start_ms = max(ideal_start_ms, last_voice_end_ms + MIN_GAP_MS)
                
                delay_ms = actual_start_ms - ideal_start_ms
                if delay_ms > 0:
                    stats["delayed"] += 1
                    stats["total_delay_ms"] += delay_ms
                    self.logger.log(f"Seg {idx}: WAITING {delay_ms}ms for previous voice to finish", "DEBUG")
                else:
                    stats["on_time"] += 1
                
                # ==========================================
                # STEP 4: Try to FIT voice into available space
                # ==========================================
                if next_segment_start_ms and enable_stretch:
                    # Calculate available space
                    available_space_ms = next_segment_start_ms - actual_start_ms
                    
                    if available_space_ms > 0:
                        # Có space -> cố gắng fit vào 85% space đó
                        target_duration_ms = int(available_space_ms * 0.85)
                        
                        if original_tts_duration > target_duration_ms:
                            # Voice dài hơn space -> SPEEDUP
                            speed_ratio = original_tts_duration / target_duration_ms
                            
                            # Giới hạn speed ratio hợp lý (0.6x - 2.5x)
                            if 0.6 <= speed_ratio <= 2.5:
                                aud_stretched = aud._spawn(aud.raw_data, overrides={
                                    "frame_rate": int(aud.frame_rate * speed_ratio)
                                })
                                aud_stretched = aud_stretched.set_frame_rate(aud.frame_rate)
                                aud = aud_stretched
                                stats["speedup"] += 1
                                self.logger.log(f"Seg {idx}: SPEEDUP {speed_ratio:.2f}x ({original_tts_duration}ms→{len(aud)}ms)", "DEBUG")
                            else:
                                # Speed ratio quá cực đoan -> GIỮ NGUYÊN và để tràn
                                stats["natural"] += 1
                                self.logger.log(f"Seg {idx}: KEEP NATURAL (ratio {speed_ratio:.2f}x too extreme)", "DEBUG")
                        
                        elif original_tts_duration < segment_duration_ms * 0.5:
                            # Voice quá ngắn so với segment -> slowdown nhẹ
                            target = segment_duration_ms * 0.7
                            speed_ratio = original_tts_duration / target
                            if speed_ratio >= 0.7:
                                aud_stretched = aud._spawn(aud.raw_data, overrides={
                                    "frame_rate": int(aud.frame_rate * speed_ratio)
                                })
                                aud_stretched = aud_stretched.set_frame_rate(aud.frame_rate)
                                aud = aud_stretched
                                self.logger.log(f"Seg {idx}: SLOWDOWN {speed_ratio:.2f}x for naturalness", "DEBUG")
                        else:
                            stats["natural"] += 1
                    else:
                        # Không có space (voice trước vẫn đang phát)
                        # -> Giữ nguyên voice, để nó bắt đầu sau khi voice trước xong
                        stats["natural"] += 1
                        self.logger.log(f"Seg {idx}: NO SPACE - will start after previous ends", "WARNING")
                else:
                    # Không có segment tiếp theo hoặc tắt time-stretch
                    stats["natural"] += 1
                
                # ==========================================
                # STEP 5: Add smooth fade out (tránh cắt đột ngột)
                # ==========================================
                fade_out_ms = min(200, len(aud) // 6)
                aud = aud.fade_out(fade_out_ms)
                
                # ==========================================
                # STEP 6: PLACE voice onto track
                # ==========================================
                actual_end_ms = actual_start_ms + len(aud)
                
                # Update last_voice_end for next iteration
                last_voice_end_ms = actual_end_ms
                
                # Record placement
                placements.append({
                    "seg": idx,
                    "ideal_start": ideal_start_ms,
                    "actual_start": actual_start_ms,
                    "actual_end": actual_end_ms,
                    "duration": len(aud),
                    "delay": delay_ms,
                    "text": txt[:50] + "..." if len(txt) > 50 else txt
                })
                
                # Overlay onto base track
                base = base.overlay(aud, position=actual_start_ms)
                
                # ==========================================
                # LOGGING
                # ==========================================
                if delay_ms > 100:
                    self.logger.log(
                        f"Seg {idx}/{total_segs}: @{actual_start_ms}ms (delayed +{delay_ms}ms) | {len(aud)}ms | '{txt[:30]}...'",
                        "WARNING"
                    )
                elif idx % 50 == 0 or idx == total_segs:
                    self.logger.log(f"TTS progress: {idx}/{total_segs} segments", "PROGRESS")
                
                # Memory cleanup
                if idx % 80 == 0:
                    gc.collect()
                
            except Exception as e:
                self.logger.log(f"TTS error at segment {idx}: {e}", "ERROR")
                continue
        
        # ==========================================
        # STEP 7: TRIM base track to actual content
        # ==========================================
        if placements:
            final_end = max(p['actual_end'] for p in placements)
            base = base[:final_end + 1000]  # +1s padding
        
        # ==========================================
        # STEP 8: EXPORT
        # ==========================================
        self.logger.log("Exporting final TTS track...", "INFO")
        base.export(out_file, format="mp3", bitrate="192k")
        
        # Cleanup temp files
        for f in tmp_files:
            try:
                if os.path.exists(f):
                    os.remove(f)
            except:
                pass
        
        # ==========================================
        # STEP 9: DETAILED STATISTICS
        # ==========================================
        avg_delay = stats["total_delay_ms"] / max(stats["delayed"], 1)
        
        self.logger.log("="*80, "SUCCESS")
        self.logger.log("TTS TRACK STATISTICS:", "SUCCESS")
        self.logger.log(f"  ✅ On-time segments: {stats['on_time']}", "INFO")
        self.logger.log(f"  ⏰ Delayed segments: {stats['delayed']} (avg: {avg_delay:.0f}ms)", "INFO")
        self.logger.log(f"  ⚡ Speed-adjusted: {stats['speedup']}", "INFO")
        self.logger.log(f"  🎵 Natural speed: {stats['natural']}", "INFO")
        self.logger.log(f"  📊 Total delay accumulated: {stats['total_delay_ms']/1000:.2f}s", "INFO")
        
        # Check if there are many delays
        if stats["delayed"] > total_segs * 0.3:
            self.logger.log("  ⚠️  WARNING: >30% segments delayed - voice translation may be longer than original", "WARNING")
        
        self.logger.log("="*80, "SUCCESS")
        self.logger.log(f"TTS track completed: {out_file}", "SUCCESS")
        
        gc.collect()
        
        return placements  # Return for analysis

    def _process_audio(self, in_audio, out_audio):
        """Enhanced audio processing"""
        self.logger.log("Processing audio effects...", "INFO")
        seg = AudioSegment.from_file(in_audio)
        
        if self.normalize_audio.get():
            seg = effects.normalize(seg)
            self.logger.log("Audio normalized", "DEBUG")
        
        if self.add_echo.get():
            delay = 160
            atten = seg - 12
            seg = seg.overlay(atten, position=delay)
            self.logger.log("Echo effect applied", "DEBUG")
        
        seg.export(out_audio, format="mp3", bitrate="192k")
        self.logger.log(f"Audio processing completed: {os.path.basename(out_audio)}", "SUCCESS")

    def _mix_audio(self, orig_audio, voice_audio, out_path):
        """Enhanced audio mixing"""
        self.logger.log("Mixing voice with background music...", "INFO")
        orig = AudioSegment.from_file(orig_audio)
        voice = AudioSegment.from_file(voice_audio)
        
        # Loop background if needed
        if len(orig) < len(voice):
            repeats = math.ceil(len(voice) / len(orig))
            orig = orig * repeats
        orig = orig[:len(voice)]
        
        # Attenuate background
        bg_vol = self.bg_music_volume.get()
        reduction_db = 20 * (1 - bg_vol)
        bg = orig - reduction_db
        
        # Mix tracks
        mixed = bg.overlay(voice)
        mixed = effects.normalize(mixed)
        mixed.export(out_path, format="mp3", bitrate="192k")
        
        self.logger.log(f"Audio mixing completed (BG volume: {bg_vol:.2f})", "SUCCESS")

    def _create_vi_srt(self, segments_vi, srt_path):
        """Create Vietnamese subtitle file"""
        self.logger.log("Generating SRT subtitle file...", "INFO")
        with open(srt_path, "w", encoding="utf-8") as f:
            for i, seg in enumerate(segments_vi, start=1):
                start = format_timestamp(seg['start'])
                end = format_timestamp(seg['end'])
                vi = seg.get('text_vi', '').replace("\n", " ")
                f.write(f"{i}\n{start} --> {end}\n{vi}\n\n")
        self.logger.log(f"Subtitle created: {os.path.basename(srt_path)}", "SUCCESS")

# -------------------------
# Main Entry Point
# -------------------------
if __name__ == "__main__":
    root = tk.Tk()
    app = ProVideoTranslatorApp(root)
    root.mainloop()