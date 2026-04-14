import serial
import serial.tools.list_ports
import time
import datetime
import csv
import collections
import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import re

import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import matplotlib.font_manager as fm

# Matplotlib 한글 폰트 설정 (Windows 기본 맑은 고딕)
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

class ScaleMonitorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("한성저울(HS620S) 실시간 모니터링 시스템")
        self.root.geometry("900x750")
        
        # --- 통신 설정 ---
        self.baudrate = 1200
        self.parity = serial.PARITY_EVEN
        self.bytesize = serial.SEVENBITS
        
        self.ser = None
        self.is_connected = False
        
        # --- 상태 제어 ---
        self.save_folder = os.getcwd()
        self.is_recording = False
        self.is_plotting = False
        
        # --- 데이터 저장용 ---
        self.buffer = ""
        self.csv_file = None
        self.csv_writer = None
        
        self.max_points = 100
        self.data_y = collections.deque([0.0] * self.max_points, maxlen=self.max_points)
        self.data_x = collections.deque(range(self.max_points), maxlen=self.max_points)
        
        self.create_widgets()
        
    def create_widgets(self):
        # 기본 폰트
        font_large = ("Malgun Gothic", 12, "bold")
        font_btn = ("Malgun Gothic", 16, "bold")
        font_huge = ("Arial", 46, "bold")
        
        # 1. 상단 연결 설정 프레임
        top_frame = tk.Frame(self.root, pady=10, padx=10)
        top_frame.pack(fill=tk.X)
        
        tk.Label(top_frame, text="COM 포트:", font=font_large).pack(side=tk.LEFT, padx=5)
        
        self.port_combo = ttk.Combobox(top_frame, width=20, font=font_large)
        self.port_combo.pack(side=tk.LEFT, padx=5)
        self.refresh_ports()
        
        self.btn_refresh = tk.Button(top_frame, text="🔃 새로고침", font=("Malgun Gothic", 11), command=self.refresh_ports)
        self.btn_refresh.pack(side=tk.LEFT, padx=5)
        
        self.btn_connect = tk.Button(top_frame, text="🔌 포트 연결", font=font_large, bg="#4CAF50", fg="white", width=15, command=self.toggle_connection)
        self.btn_connect.pack(side=tk.LEFT, padx=20)
        
        # 2. 폴더 프레임
        folder_frame = tk.Frame(self.root, pady=5, padx=10)
        folder_frame.pack(fill=tk.X)
        
        tk.Label(folder_frame, text="데이터 폴더:", font=("Malgun Gothic", 12, "bold")).pack(side=tk.LEFT, padx=5)
        self.lbl_folder = tk.Label(folder_frame, text=self.save_folder, font=("Malgun Gothic", 11), bg="#f0f0f0", width=60, anchor="w", relief="sunken")
        self.lbl_folder.pack(side=tk.LEFT, padx=5)
        
        self.btn_folder = tk.Button(folder_frame, text="📂 변경", font=("Malgun Gothic", 11), command=self.change_folder)
        self.btn_folder.pack(side=tk.LEFT, padx=5)

        # 3. 조작 버튼 프레임 (크고 눈에 띄게)
        action_frame = tk.Frame(self.root, pady=15, padx=10)
        action_frame.pack(fill=tk.X)
        
        # 플롯 컨트롤 버튼
        self.btn_plot = tk.Button(action_frame, text="📈 화면 그래프 시작", font=font_btn, bg="#2196F3", fg="white", height=2, state="disabled", command=self.toggle_plotting)
        self.btn_plot.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=10)
        
        # 기록(저장) 컨트롤 버튼
        self.btn_record = tk.Button(action_frame, text="💾 CSV 저장 시작", font=font_btn, bg="#E91E63", fg="white", height=2, state="disabled", command=self.toggle_recording)
        self.btn_record.pack(side=tk.RIGHT, expand=True, fill=tk.X, padx=10)
        
        # 4. 현재 측정값 표시 프레임
        val_frame = tk.Frame(self.root, bg="black", pady=15)
        val_frame.pack(fill=tk.X, padx=10)
        
        self.lbl_value = tk.Label(val_frame, text="STANDBY", font=font_huge, fg="#00FF00", bg="black", anchor="center")
        self.lbl_value.pack(expand=True)
        
        # 5. 그래프 프레임
        plot_frame = tk.Frame(self.root, padx=10, pady=5)
        plot_frame.pack(fill=tk.BOTH, expand=True)
        
        self.fig, self.ax = plt.subplots(figsize=(8, 3), dpi=100)
        self.fig.patch.set_facecolor('#f8f9fa')
        self.ax.set_facecolor('#ffffff')
        self.line, = self.ax.plot(self.data_x, self.data_y, '-', color="#1976D2", linewidth=2.5)
        self.ax.set_ylim(-1, 1)
        self.ax.set_title("실시간 시계열 측정값 (최근 100 데이터)", fontsize=13, fontweight='bold')
        self.ax.grid(True, linestyle='--', alpha=0.6)
        
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        # 6. 하단 상태 표시바
        self.lbl_status = tk.Label(self.root, text=" 🟢 상태: 단절됨 (연결 대기 중...)", font=("Malgun Gothic", 10), bg="#e0e0e0", anchor="w")
        self.lbl_status.pack(side=tk.BOTTOM, fill=tk.X)

    def change_folder(self):
        new_folder = filedialog.askdirectory(initialdir=self.save_folder, title="데이터 저장 폴더 선택")
        if new_folder:
            self.save_folder = new_folder
            self.lbl_folder.config(text=self.save_folder)
            
    def refresh_ports(self):
        ports = serial.tools.list_ports.comports()
        combo_vals = [f"{p.device}: {p.description}" for p in ports]
        self.port_combo['values'] = combo_vals
        
        if combo_vals:
            target_index = 0
            
            # 사용자 편의를 위해 "CP210" 칩셋(주로 저울/산업용 케이블)을 자동 탐색하여 우선 지정
            for i, val in enumerate(combo_vals):
                if "cp210" in val.lower():
                    target_index = i
                    break
                    
            self.port_combo.current(target_index)
            
    def toggle_connection(self):
        if self.is_connected:
            self.disconnect()
        else:
            self.connect()
            
    def connect(self):
        sel = self.port_combo.get()
        if not sel:
            messagebox.showwarning("포트 오류", "COM 포트를 선택하세요.")
            return
            
        port_name = sel.split(":")[0].strip()
        
        try:
            self.ser = serial.Serial(
                port=port_name,
                baudrate=self.baudrate,
                bytesize=self.bytesize,
                parity=self.parity,
                stopbits=serial.STOPBITS_ONE,
                timeout=0  # Non-blocking
            )
            
            self.is_connected = True
            self.btn_connect.config(text="🔌 연결 해제", bg="#757575")
            self.lbl_status.config(text=f" 🟢 상태: {port_name} 포트 연결됨")
            self.port_combo.config(state="disabled")
            self.btn_refresh.config(state="disabled")
            self.btn_folder.config(state="disabled") # 연결 중엔 폴더 변경 금지
            
            # 액션 버튼 활성화
            self.btn_plot.config(state="normal")
            self.btn_record.config(state="normal")
            
            self.buffer = ""
            
            # 읽기 루프 스케줄링
            self.root.after(20, self.read_loop)
            
        except Exception as e:
            messagebox.showerror("연결 실패", f"포트를 열 수 없습니다.\n{e}")

    def disconnect(self):
        # 안전한 종료를 위해 기록/플롯 중지
        if self.is_recording:
            self.toggle_recording()
        if self.is_plotting:
            self.toggle_plotting()
            
        self.is_connected = False
        if self.ser and self.ser.is_open:
            self.ser.close()
            
        self.btn_connect.config(text="🔌 포트 연결", bg="#4CAF50")
        self.lbl_status.config(text=" 🟢 상태: 포트 연결 해제됨")
        
        self.port_combo.config(state="normal")
        self.btn_refresh.config(state="normal")
        self.btn_folder.config(state="normal")
        
        self.btn_plot.config(state="disabled")
        self.btn_record.config(state="disabled")
        
        self.lbl_value.config(text="STANDBY", fg="#00FF00")

    def toggle_plotting(self):
        if not self.is_plotting:
            self.is_plotting = True
            self.btn_plot.config(text="🛑 화면 그래프 정지", bg="#FF9800")
            
            # 그래프 초기화
            self.data_y = collections.deque([0.0] * self.max_points, maxlen=self.max_points)
            self.line.set_ydata(list(self.data_y))
            self.canvas.draw_idle()
        else:
            self.is_plotting = False
            self.btn_plot.config(text="📈 화면 그래프 시작", bg="#2196F3")

    def toggle_recording(self):
        if not self.is_recording:
            # 기록(저장) 시작
            now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            csv_filename = f"scale_data_{now_str}.csv"
            full_path = os.path.join(self.save_folder, csv_filename)
            
            try:
                self.csv_file = open(full_path, 'w', newline='', encoding='utf-8-sig')
                self.csv_writer = csv.writer(self.csv_file)
                self.csv_writer.writerow(["Timestamp", "Raw Data", "Parsed Weight"])
                
                self.is_recording = True
                self.btn_record.config(text="🛑 CSV 저장 종료", bg="#9C27B0")
                self.lbl_status.config(text=f" 🔴 상태: 파일 ➡️ {full_path} 저장 중...")
            except Exception as e:
                messagebox.showerror("파일 쓰기 오류", f"해당 경로에 저장할 수 없습니다.\n{e}")
        else:
            # 기록(저장) 종료
            self.is_recording = False
            self.btn_record.config(text="💾 CSV 저장 시작", bg="#E91E63")
            if self.csv_file:
                self.csv_file.close()
                self.csv_file = None
                self.csv_writer = None
            self.lbl_status.config(text=" 🟢 상태: 파일 쓰기 중지됨")

    def read_loop(self):
        if not self.is_connected:
            return
            
        try:
            if self.ser.in_waiting > 0:
                raw_data = self.ser.read(self.ser.in_waiting)
                text = raw_data.decode('ascii', errors='ignore')
                self.buffer += text
                self.buffer = self.buffer.replace('\r', '\n')
                
                while '\n' in self.buffer:
                    line, self.buffer = self.buffer.split('\n', 1)
                    line = line.strip()
                    
                    if any(c.isdigit() for c in line) and len(line) > 2:
                        self.process_line(line)
        except Exception as e:
            print(f"Reading error: {e}")
            self.disconnect()
            
        if self.is_connected:
            # UI 블로킹 없이 20ms마다 버퍼 읽음
            self.root.after(20, self.read_loop)
            
    def process_line(self, line):
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        
        # UI 라벨에는 항상 표시 (그래프 렌더링/파일저장 유무 상관없이 보여줌)
        self.lbl_value.config(text=line)
        
        # 무게 숫자만 추출 시도 (그래프 및 보조용 데이터)
        clean_str = line.replace(' ', '').replace('+', '')
        match = re.search(r'[-+]?\d+\.\d+', clean_str)
        if not match:
            match = re.search(r'[-+]?\d+', clean_str)
            
        float_val = 0.0
        if match:
            try:
                float_val = float(match.group())
            except ValueError:
                pass
                
        # CSV 추가 작업
        if self.is_recording and self.csv_writer:
            self.csv_writer.writerow([timestamp, line, float_val])
            self.csv_file.flush()
            
        # 그래프 업데이트 작업
        if self.is_plotting:
            self.data_y.append(float_val)
            self.line.set_ydata(list(self.data_y))
            
            # Y축 자동 조정
            min_y, max_y = min(self.data_y), max(self.data_y)
            # 변동이 없으면 여백 0.5 정도 부여
            margin = max(abs(max_y - min_y) * 0.1, 0.5)
            self.ax.set_ylim(min_y - margin, max_y + margin)
            
            self.canvas.draw_idle()

if __name__ == "__main__":
    root = tk.Tk()
    app = ScaleMonitorApp(root)
    
    # 윈도우 x버튼 클릭 시 연결 안전 종료 처리
    def on_closing():
        if app.is_connected:
            try:
                app.disconnect()
            except:
                pass
        root.quit()
        root.destroy()
        sys.exit(0)  # 터미널 프로세스까지 강제로 완전 종료
        
    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()
