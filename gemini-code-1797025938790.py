import math
import os
import random
import struct
import tempfile
import threading
import time
import wave

import pygame

try:
  import cv2
except ImportError:
  cv2 = None

try:
  import mediapipe as mp
except ImportError:
  mp = None

try:
  import winsound
except ImportError:
  winsound = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(SCRIPT_DIR)

# --- АУДІО ---
audio_dir = None
audio_files = {}
audio_muted = False
audio_resume_timer = None
audio_settings_timer = None
audio_settings_lock = threading.Lock()
music_volume = 0.25
effects_volume = 1.0


def write_tone_file(path, notes, volume):
  sample_rate = 22050
  with wave.open(path, "wb") as audio_file:
    audio_file.setnchannels(1)
    audio_file.setsampwidth(2)
    audio_file.setframerate(sample_rate)
    for frequency, duration in notes:
      sample_count = int(sample_rate * duration)
      samples = bytearray()
      for index in range(sample_count):
        fade_in = min(1.0, index / (sample_rate * 0.01))
        fade_out = min(1.0, (sample_count - index) / (sample_rate * 0.03))
        envelope = min(fade_in, fade_out)
        val = int(32767 * volume * envelope * math.sin(2 * math.pi * frequency * index / sample_rate))
        samples.extend(struct.pack("<h", val))
      audio_file.writeframes(samples)


def write_audio_files():
  if not audio_files:
    return
  write_tone_file(
    audio_files["music"],
    [(f, 0.45) for f in (392, 523, 587, 523, 440, 523, 659, 523, 392, 523, 587, 523, 440, 392, 349, 392)],
    0.08 * music_volume,
  )
  write_tone_file(audio_files["wall"], [(740, 0.06)], 0.20 * effects_volume)
  write_tone_file(audio_files["paddle"], [(440, 0.06), (660, 0.08)], 0.22 * effects_volume)
  write_tone_file(audio_files["brick"], [(880, 0.05), (660, 0.07)], 0.20 * effects_volume)
  write_tone_file(audio_files["miss"], [(330, 0.11), (220, 0.17)], 0.22 * effects_volume)
  write_tone_file(audio_files["win"], [(523, 0.11), (659, 0.11), (784, 0.11), (1047, 0.22)], 0.22 * effects_volume)
  write_tone_file(audio_files["three"], [(523, 0.14)], 0.20 * effects_volume)
  write_tone_file(audio_files["two"], [(659, 0.14)], 0.20 * effects_volume)
  write_tone_file(audio_files["one"], [(784, 0.14)], 0.20 * effects_volume)
  write_tone_file(audio_files["go"], [(880, 0.10), (1047, 0.20)], 0.22 * effects_volume)


def initialize_audio():
  global audio_dir, audio_files
  if winsound is None:
    return
  audio_dir = tempfile.mkdtemp(prefix="neon_breaker_audio_")
  audio_files = {
    k: os.path.join(audio_dir, f"{k}.wav")
    for k in ("music", "wall", "paddle", "brick", "miss", "win", "three", "two", "one", "go")
  }
  try:
    write_audio_files()
  except OSError:
    audio_files = {}
    return
  start_background_music()


def start_background_music():
  if winsound is not None and audio_files and not audio_muted:
    winsound.PlaySound(
      audio_files["music"],
      winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP,
    )


def apply_audio_settings():
  global audio_resume_timer
  if winsound is None or not audio_files:
    return
  with audio_settings_lock:
    if audio_resume_timer is not None:
      audio_resume_timer.cancel()
      audio_resume_timer = None
    winsound.PlaySound(None, 0)
    try:
      write_audio_files()
    except (OSError, wave.Error):
      pass
    start_background_music()


def schedule_audio_settings():
  global audio_settings_timer
  if winsound is None or not audio_files:
    return
  if audio_settings_timer is not None:
    audio_settings_timer.cancel()
  audio_settings_timer = threading.Timer(0.18, apply_audio_settings)
  audio_settings_timer.daemon = True
  audio_settings_timer.start()


def resume_background_music():
  global audio_resume_timer
  audio_resume_timer = None
  start_background_music()


def play_sound(name):
  global audio_resume_timer
  if winsound is None or not audio_files or audio_muted:
    return
  path = audio_files.get(name)
  if not path:
    return
  winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
  if audio_resume_timer is not None:
    audio_resume_timer.cancel()
  durations = {
    "wall": 0.06,
    "paddle": 0.14,
    "brick": 0.12,
    "miss": 0.28,
    "win": 0.55,
    "three": 0.14,
    "two": 0.14,
    "one": 0.14,
    "go": 0.30,
  }
  audio_resume_timer = threading.Timer(durations.get(name, 0.12), resume_background_music)
  audio_resume_timer.daemon = True
  audio_resume_timer.start()


def toggle_audio():
  global audio_muted, audio_resume_timer
  audio_muted = not audio_muted
  if audio_resume_timer is not None:
    audio_resume_timer.cancel()
    audio_resume_timer = None
  if winsound is not None:
    if audio_muted:
      winsound.PlaySound(None, 0)
    else:
      start_background_music()


def stop_audio():
  if audio_settings_timer is not None:
    audio_settings_timer.cancel()
  if audio_resume_timer is not None:
    audio_resume_timer.cancel()
  if winsound is not None:
    with audio_settings_lock:
      winsound.PlaySound(None, 0)
  for path in audio_files.values():
    if os.path.exists(path):
      try:
        os.remove(path)
      except OSError:
        pass
  if audio_dir and os.path.isdir(audio_dir):
    try:
      os.rmdir(audio_dir)
    except OSError:
      pass


# --- КАМЕРА ТА MEDIAPIPE (БЕЗ ВИВОДУ ВІДЕО НА ЕКРАН) ---
def find_working_camera(max_index=5):
  if cv2 is None:
    return None
  backend = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY
  for index in range(max_index):
    cap_test = cv2.VideoCapture(index, backend)
    if not cap_test.isOpened():
      cap_test.release()
      continue
    ok, frame = cap_test.read()
    cap_test.release()
    if ok and frame is not None:
      return index
  return None


def init_hand_tracker():
  cap = None
  hands = None
  if cv2 is not None:
    cam_idx = find_working_camera()
    if cam_idx is not None:
      backend = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY
      cap_try = cv2.VideoCapture(cam_idx, backend)
      if cap_try.isOpened():
        cap = cap_try
      else:
        cap_try.release()

  if mp is not None:
    try:
      mp_hands = mp.solutions.hands
      hands = mp_hands.Hands(
        static_image_mode=False,
        max_num_hands=1,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5,
      )
    except Exception as err:
      print("Не вдалося запустити MediaPipe Hands:", err)
      hands = None

  return cap, hands


def read_hand_normalized_x(cap, hands):
  """Повертає нормалізовану X-координату долоні [0.0..1.0] або None, якщо руку не видно."""
  if cap is None or not cap.isOpened() or cv2 is None or hands is None:
    return None
  ok, frame = cap.read()
  if not ok or frame is None:
    return None
  frame = cv2.flip(frame, 1)
  rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
  try:
    res = hands.process(rgb)
    if res.multi_hand_landmarks:
      lm = res.multi_hand_landmarks[0].landmark
      palm_x = (lm[0].x + lm[5].x + lm[9].x + lm[17].x) / 4.0
      palm_x = max(0.05, min(0.95, palm_x))
      return (palm_x - 0.05) / 0.90
  except Exception:
    pass
  return None


# --- КОЛЬОРИ ТА СТИЛІ ---
def hex_to_rgb(hex_str):
  h = hex_str.lstrip("#")
  return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def blend_rgb(c1, c2, t):
  t = max(0.0, min(1.0, t))
  return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


PADDLE_STYLES = (
  ("Класична", hex_to_rgb("#22d3ee"), 126),
  ("Широка", hex_to_rgb("#38bdf8"), 168),
  ("Вузька", hex_to_rgb("#f472b6"), 92),
)

BALL_STYLES = (
  ("Неонова хвиля", "wave", hex_to_rgb("#22d3ee")),
  ("Орбіта", "orbit", hex_to_rgb("#c084fc")),
  ("Кристал", "crystal", hex_to_rgb("#f472b6")),
)

THEMES = (
  {
    "name": "Synthwave",
    "bg": hex_to_rgb("#090517"),
    "panel": hex_to_rgb("#120929"),
    "border": hex_to_rgb("#c084fc"),
    "accent": hex_to_rgb("#22d3ee"),
    "pink": hex_to_rgb("#f472b6"),
    "bricks": [
      hex_to_rgb("#f472b6"),
      hex_to_rgb("#c084fc"),
      hex_to_rgb("#22d3ee"),
      hex_to_rgb("#fb923c"),
      hex_to_rgb("#facc15"),
    ],
  },
  {
    "name": "Неон",
    "bg": hex_to_rgb("#060b19"),
    "panel": hex_to_rgb("#0d1730"),
    "border": hex_to_rgb("#22d3ee"),
    "accent": hex_to_rgb("#67e8f9"),
    "pink": hex_to_rgb("#818cf8"),
    "bricks": [
      hex_to_rgb("#22d3ee"),
      hex_to_rgb("#38bdf8"),
      hex_to_rgb("#818cf8"),
      hex_to_rgb("#c084fc"),
      hex_to_rgb("#f472b6"),
    ],
  },
  {
    "name": "Пастель",
    "bg": hex_to_rgb("#151129"),
    "panel": hex_to_rgb("#221b40"),
    "border": hex_to_rgb("#d8b4fe"),
    "accent": hex_to_rgb("#f9a8d4"),
    "pink": hex_to_rgb("#a7f3d0"),
    "bricks": [
      hex_to_rgb("#f9a8d4"),
      hex_to_rgb("#d8b4fe"),
      hex_to_rgb("#a7f3d0"),
      hex_to_rgb("#fde68a"),
      hex_to_rgb("#93c5fd"),
    ],
  },
  {
    "name": "Захід сонця",
    "bg": hex_to_rgb("#18071a"),
    "panel": hex_to_rgb("#290c2d"),
    "border": hex_to_rgb("#fb7185"),
    "accent": hex_to_rgb("#fbbf24"),
    "pink": hex_to_rgb("#e879f9"),
    "bricks": [
      hex_to_rgb("#fb7185"),
      hex_to_rgb("#fb923c"),
      hex_to_rgb("#fbbf24"),
      hex_to_rgb("#e879f9"),
      hex_to_rgb("#38bdf8"),
    ],
  },
)

LEVELS = (
  {"name": "1 — Легкий", "stage": "STAGE 01: MIDNIGHT GRID", "w": 1040, "h": 700, "cols": 8, "rows": 4, "speed": 6.4},
  {"name": "2 — Середній", "stage": "STAGE 02: CYBER HORIZON", "w": 1140, "h": 760, "cols": 9, "rows": 5, "speed": 8.0},
  {"name": "3 — Важкий", "stage": "STAGE 03: NEON OVERDRIVE", "w": 1240, "h": 820, "cols": 10, "rows": 5, "speed": 9.8},
)


# --- МАЛЮВАННЯ НЕОНОВИХ ЕЛЕМЕНТІВ ---
def get_font(size, bold=True):
  for name in ("Segoe UI", "Arial", "DejaVu Sans", "Liberation Sans"):
    path = pygame.font.match_font(name, bold=bold)
    if path:
      return pygame.font.Font(path, size)
  return pygame.font.SysFont(None, size, bold=bold)


def draw_glow_rect(surface, rect, color, glow_color, radius=14, border_w=2, fill_color=None):
  for pad, alpha in ((10, 26), (6, 48), (3, 75)):
    glow_surf = pygame.Surface((rect.w + pad * 2, rect.h + pad * 2), pygame.SRCALPHA)
    pygame.draw.rect(
      glow_surf,
      (*glow_color, alpha),
      glow_surf.get_rect(),
      border_radius=radius + pad // 2,
      width=3,
    )
    surface.blit(glow_surf, (rect.x - pad, rect.y - pad))

  if fill_color is not None:
    pygame.draw.rect(surface, fill_color, rect, border_radius=radius)
  if border_w > 0:
    pygame.draw.rect(surface, color, rect, border_radius=radius, width=border_w)


def draw_chamfer_rect(surface, rect, color, glow_color, cut=16, border_w=2, fill_color=None):
  x, y, w, h = rect.x, rect.y, rect.w, rect.h
  pts = [
    (x + cut, y),
    (x + w - cut, y),
    (x + w, y + cut),
    (x + w, y + h - cut),
    (x + w - cut, y + h),
    (x + cut, y + h),
    (x, y + h - cut),
    (x, y + cut),
  ]
  for pad, alpha in ((8, 28), (4, 55)):
    s = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    shifted = [(px - x + pad, py - y + pad) for px, py in pts]
    pygame.draw.polygon(s, (*glow_color, alpha), shifted, width=3)
    surface.blit(s, (x - pad, y - pad))

  if fill_color is not None:
    pygame.draw.polygon(surface, fill_color, pts)
  if border_w > 0:
    pygame.draw.polygon(surface, color, pts, width=border_w)


def draw_synthwave_scene(surface, arena_rect, theme):
  bg = theme["bg"]
  accent = theme["accent"]
  pink = theme["pink"]
  border = theme["border"]

  surface.fill(bg)

  w, h = surface.get_size()
  grid_col = blend_rgb(bg, border, 0.14)
  for gx in range(0, w, 48):
    pygame.draw.line(surface, grid_col, (gx, 0), (gx, h), 1)
  for gy in range(0, h, 48):
    pygame.draw.line(surface, grid_col, (0, gy), (w, gy), 1)

  draw_chamfer_rect(
    surface,
    arena_rect,
    accent,
    border,
    cut=20,
    border_w=2,
    fill_color=blend_rgb(bg, (8, 4, 20), 0.7),
  )

  prev_clip = surface.get_clip()
  inner = arena_rect.inflate(-6, -6)
  surface.set_clip(inner)

  horizon_y = inner.y + int(inner.h * 0.62)
  sun_x = inner.centerx
  sun_y = horizon_y - 24
  sun_r = min(64, int(inner.w * 0.085))

  for gr, a in ((sun_r + 18, 22), (sun_r + 9, 45)):
    gs = pygame.Surface((gr * 2, gr * 2), pygame.SRCALPHA)
    pygame.draw.circle(gs, (*pink, a), (gr, gr), gr)
    surface.blit(gs, (sun_x - gr, sun_y - gr))

  pygame.draw.circle(surface, (251, 191, 36), (sun_x, sun_y), sun_r)
  pygame.draw.circle(surface, (251, 113, 133), (sun_x, sun_y), sun_r, width=2)

  stripe_col = blend_rgb(bg, (8, 4, 20), 0.7)
  for sy, sh in ((sun_y + 6, 3), (sun_y + 17, 4), (sun_y + 29, 5), (sun_y + 42, 6)):
    pygame.draw.rect(surface, stripe_col, (sun_x - sun_r - 2, sy, (sun_r + 2) * 2, sh))

  m_col = blend_rgb(bg, border, 0.75)
  m_fill = blend_rgb(bg, (30, 27, 75), 0.55)
  left_mtn = [
    (inner.x + 8, horizon_y),
    (inner.x + 70, horizon_y - 44),
    (inner.x + 125, horizon_y - 18),
    (inner.x + 185, horizon_y - 58),
    (inner.x + 245, horizon_y - 14),
    (inner.x + 305, horizon_y - 30),
    (inner.x + 350, horizon_y),
  ]
  right_mtn = [(inner.right - (px - inner.x), py) for px, py in left_mtn]
  for poly in (left_mtn, right_mtn):
    pygame.draw.polygon(surface, m_fill, poly)
    pygame.draw.polygon(surface, m_col, poly, width=2)
    for idx in range(1, len(poly) - 1):
      pygame.draw.line(surface, blend_rgb(bg, accent, 0.35), poly[idx], (poly[idx][0], horizon_y), 1)

  pygame.draw.line(surface, blend_rgb(bg, pink, 0.4), (inner.x, horizon_y), (inner.right, horizon_y), 6)
  pygame.draw.line(surface, accent, (inner.x, horizon_y), (inner.right, horizon_y), 2)

  floor_col = blend_rgb(bg, border, 0.32)
  bottom_span = inner.bottom - horizon_y
  for step in range(1, 8):
    ratio = (step / 7.0) ** 1.55
    y = horizon_y + int(bottom_span * ratio)
    pygame.draw.line(surface, floor_col, (inner.x, y), (inner.right, y), 1)

  cols_grid = 14
  for i in range(cols_grid + 1):
    t = i / cols_grid
    bx = inner.x + 16 + int(t * (inner.w - 32))
    tx = sun_x + int((bx - sun_x) * 0.45)
    pygame.draw.line(surface, floor_col, (tx, horizon_y), (bx, inner.bottom), 1)

  surface.set_clip(prev_clip)


def draw_paddle(surface, rect, style_idx):
  _, color, _ = PADDLE_STYLES[style_idx]
  draw_glow_rect(
    surface,
    rect,
    color,
    color,
    radius=rect.h // 2,
    border_w=2,
    fill_color=blend_rgb((10, 8, 25), color, 0.35),
  )
  arc_w = min(rect.w - 16, 110)
  arc_h = 28
  arc_rect = pygame.Rect(rect.centerx - arc_w // 2, rect.y - arc_h + 4, arc_w, arc_h * 2)
  s = pygame.Surface((arc_rect.w, arc_rect.h), pygame.SRCALPHA)
  pygame.draw.arc(s, (*color, 130), (0, 0, arc_rect.w, arc_rect.h), 0, math.pi, 2)
  surface.blit(s, arc_rect.topleft)

  pygame.draw.circle(surface, color, rect.center, 7)
  pygame.draw.circle(surface, (255, 255, 255), rect.center, 3)

  for side in (-1, 1):
    for step in range(1, 4):
      cx = rect.centerx + side * step * 16
      if rect.x + 12 < cx < rect.right - 12:
        cy = rect.centery
        pts = [
          (cx - side * 4, cy - 4),
          (cx + side * 2, cy),
          (cx - side * 4, cy + 4),
        ]
        pygame.draw.lines(surface, (255, 255, 255), False, pts, 2)


def draw_ball(surface, pos, radius, ball_style_idx, angle_rot):
  _, mode, base_col = BALL_STYLES[ball_style_idx]
  cx, cy = int(pos[0]), int(pos[1])

  glow_r = radius + 10
  gs = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
  pygame.draw.circle(gs, (*base_col, 48), (glow_r, glow_r), glow_r)
  pygame.draw.circle(gs, (*base_col, 95), (glow_r, glow_r), radius + 4)
  surface.blit(gs, (cx - glow_r, cy - glow_r))

  if mode == "wave":
    pygame.draw.circle(surface, blend_rgb((15, 10, 35), base_col, 0.45), (cx, cy), radius)
    pygame.draw.circle(surface, base_col, (cx, cy), radius, width=2)
    pygame.draw.circle(surface, (255, 255, 255), (cx, cy), max(3, radius // 3))
  elif mode == "orbit":
    pygame.draw.circle(surface, (36, 18, 72), (cx, cy), radius)
    pygame.draw.circle(surface, (192, 132, 252), (cx, cy), radius, width=2)
    for tilt, ring_col in ((0.4, (34, 211, 238)), (-0.4, (251, 191, 36))):
      pts = []
      for i in range(25):
        a = 2 * math.pi * i / 24
        lx = (radius + 6) * math.cos(a)
        ly = 5.5 * math.sin(a)
        rx = lx * math.cos(tilt) - ly * math.sin(tilt)
        ry = lx * math.sin(tilt) + ly * math.cos(tilt)
        pts.append((cx + rx, cy + ry))
      pygame.draw.lines(surface, ring_col, True, pts, 2)
    pygame.draw.circle(surface, (255, 255, 255), (cx, cy), max(3, radius // 3))
  else:
    pts = []
    for i in range(8):
      a = angle_rot + i * math.pi / 4
      r = radius + 2 if i % 2 == 0 else radius - 3
      pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pygame.draw.polygon(surface, blend_rgb((20, 25, 55), base_col, 0.5), pts)
    pygame.draw.polygon(surface, (244, 114, 182), pts, width=2)
    pygame.draw.circle(surface, (255, 255, 255), (cx, cy), 3)


def draw_brick(surface, rect, col):
  fill = blend_rgb((14, 10, 28), col, 0.32)
  highlight = blend_rgb(col, (255, 255, 255), 0.45)
  pygame.draw.rect(surface, fill, rect, border_radius=5)
  pygame.draw.rect(surface, col, rect, border_radius=5, width=2)
  if rect.w > 18 and rect.h > 8:
    pygame.draw.line(
      surface,
      highlight,
      (rect.x + 6, rect.y + 4),
      (rect.right - 6, rect.y + 4),
      1,
    )


def draw_slider(surface, track_rect, value, col, font_sm, label_text):
  lbl = font_sm.render(label_text, True, col)
  surface.blit(lbl, (track_rect.centerx - lbl.get_width() // 2, track_rect.y - 28))

  pygame.draw.rect(surface, (45, 55, 75), track_rect, border_radius=track_rect.h // 2)
  fill_w = max(12, int(track_rect.w * value))
  fill_rect = pygame.Rect(track_rect.x, track_rect.y, fill_w, track_rect.h)
  pygame.draw.rect(surface, col, fill_rect, border_radius=track_rect.h // 2)

  knob_x = track_rect.x + int(track_rect.w * value)
  knob_y = track_rect.centery
  pygame.draw.circle(surface, (248, 250, 252), (knob_x, knob_y), 10)
  pygame.draw.circle(surface, col, (knob_x, knob_y), 10, width=2)


# --- ГОЛОВНА ГРА ---
def main():
  global music_volume, effects_volume

  pygame.init()
  initialize_audio()
  cap, hands = init_hand_tracker()
  hand_smooth_x = None

  paddle_idx = 0
  ball_idx = 1
  theme_idx = 0
  level_idx = 0

  screen_mode = "menu"
  level_cfg = LEVELS[level_idx]
  win = pygame.display.set_mode((level_cfg["w"], level_cfg["h"]))
  pygame.display.set_caption("Neon Breaker | Synthwave Arcade Pong")
  icon_path = os.path.join(SCRIPT_DIR, "assets", "neon_breaker_logo.png")
  pygame.display.set_icon(pygame.image.load(icon_path).convert_alpha())
  clock = pygame.time.Clock()

  font_title = get_font(38, bold=True)
  font_sec = get_font(18, bold=True)
  font_btn = get_font(16, bold=True)
  font_sm = get_font(14, bold=True)
  font_hud_lg = get_font(22, bold=True)
  font_hud_md = get_font(15, bold=True)
  font_count = get_font(84, bold=True)

  score = 0
  hi_score = 12800
  combo = 0
  lives = 3

  paddle_rect = pygame.Rect(0, 0, 126, 18)
  ball_pos = [0.0, 0.0]
  ball_vel = [6.4, -6.4]
  ball_radius = 12
  ball_angle = 0.0
  trail = []
  sparks = []
  bricks = []

  countdown_steps = (
    ("3", (34, 211, 238), "three"),
    ("2", (192, 132, 252), "two"),
    ("1", (244, 114, 182), "one"),
    ("GO!", (52, 211, 153), "go"),
  )
  countdown_idx = 0
  countdown_timer = 0.0

  dragging_slider = None

  def get_arena_rect():
    w, h = win.get_size()
    margin_x = 76
    top_y = 92
    bottom_y = 56
    return pygame.Rect(margin_x, top_y, w - margin_x * 2, h - top_y - bottom_y)

  def build_bricks():
    bricks.clear()
    cfg = LEVELS[level_idx]
    theme = THEMES[theme_idx]
    arena = get_arena_rect()
    cols, rows = cfg["cols"], cfg["rows"]
    pad_x = 18
    gap_x = 8
    gap_y = 8
    usable_w = arena.w - pad_x * 2 - gap_x * (cols - 1)
    bw = usable_w / cols
    bh = 20
    start_y = arena.y + 24

    for r in range(rows):
      col = theme["bricks"][r % len(theme["bricks"])]
      for c in range(cols):
        bx = arena.x + pad_x + c * (bw + gap_x)
        by = start_y + r * (bh + gap_y)
        bricks.append([pygame.Rect(int(bx), int(by), int(bw), bh), col])

  def start_new_game():
    nonlocal score, combo, lives, screen_mode, countdown_idx, countdown_timer, ball_angle, hand_smooth_x
    cfg = LEVELS[level_idx]
    if win.get_size() != (cfg["w"], cfg["h"]):
      pygame.display.set_mode((cfg["w"], cfg["h"]))

    score = 0
    combo = 0
    lives = 3
    ball_angle = 0.0
    hand_smooth_x = None
    trail.clear()
    sparks.clear()

    arena = get_arena_rect()
    pw = PADDLE_STYLES[paddle_idx][2]
    paddle_rect.size = (pw, 18)
    paddle_rect.centerx = arena.centerx
    paddle_rect.bottom = arena.bottom - 20

    ball_pos[:] = [arena.centerx, paddle_rect.top - 48]
    spd = cfg["speed"]
    ang = random.uniform(-0.65, 0.65)
    ball_vel[:] = [spd * math.sin(ang), -spd * math.cos(ang)]

    build_bricks()
    countdown_idx = 0
    countdown_timer = time.perf_counter()
    screen_mode = "countdown"
    play_sound(countdown_steps[0][2])

  def apply_window_for_level():
    cfg = LEVELS[level_idx]
    if win.get_size() != (cfg["w"], cfg["h"]):
      pygame.display.set_mode((cfg["w"], cfg["h"]))

  def update_paddle_position(arena, dt):
    nonlocal hand_smooth_x
    min_x = arena.x + paddle_rect.w // 2 + 8
    max_x = arena.right - paddle_rect.w // 2 - 8

    # 1. Керування рукою через камеру (без виводу відео на екран)
    norm_x = read_hand_normalized_x(cap, hands)
    if norm_x is not None:
      target_x = min_x + norm_x * (max_x - min_x)
      if hand_smooth_x is None:
        hand_smooth_x = target_x
      else:
        alpha = min(1.0, dt * 16.0)
        hand_smooth_x = hand_smooth_x * (1.0 - alpha) + target_x * alpha
      paddle_rect.centerx = max(min_x, min(max_x, int(hand_smooth_x)))

    # 2. Паралельне керування з клавіатури
    keys = pygame.key.get_pressed()
    move_dir = (1 if (keys[pygame.K_RIGHT] or keys[pygame.K_d]) else 0) - (
      1 if (keys[pygame.K_LEFT] or keys[pygame.K_a]) else 0
    )
    if move_dir != 0:
      paddle_rect.centerx = max(min_x, min(max_x, paddle_rect.centerx + move_dir * 10))
      hand_smooth_x = float(paddle_rect.centerx)

  running = True
  while running:
    dt_ms = clock.tick(60)
    dt = dt_ms / 1000.0
    t_now = time.perf_counter()
    w, h = win.get_size()
    theme = THEMES[theme_idx]
    arena = get_arena_rect()

    for event in pygame.event.get():
      if event.type == pygame.QUIT:
        running = False
      elif event.type == pygame.KEYDOWN:
        if event.key == pygame.K_s:
          toggle_audio()
        elif event.key in (pygame.K_ESCAPE, pygame.K_m):
          if screen_mode == "settings":
            screen_mode = "menu"
          elif screen_mode != "menu":
            screen_mode = "menu"
        elif screen_mode == "menu":
          if event.key == pygame.K_1:
            paddle_idx = 0
          elif event.key == pygame.K_2:
            paddle_idx = 1
          elif event.key == pygame.K_3:
            paddle_idx = 2
          elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
            start_new_game()
        elif screen_mode in ("gameover", "win"):
          if event.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_r):
            start_new_game()

      elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        mx, my = event.pos
        if screen_mode == "menu":
          settings_btn_rect = pygame.Rect(w - 220, 32, 165, 38)
          if settings_btn_rect.collidepoint(mx, my):
            screen_mode = "settings"
            continue

          start_btn_rect = pygame.Rect(w // 2 - 110, h - 98, 220, 48)
          if start_btn_rect.collidepoint(mx, my):
            start_new_game()
            continue

          for i in range(3):
            cx = w // 2 + (i - 1) * 210
            if pygame.Rect(cx - 88, 155, 176, 72).collidepoint(mx, my):
              paddle_idx = i

          for i in range(3):
            cx = w // 2 + (i - 1) * 210
            if pygame.Rect(cx - 88, 265, 176, 76).collidepoint(mx, my):
              ball_idx = i

          for i in range(4):
            cx = w // 2 + (i - 1.5) * 190
            if pygame.Rect(cx - 82, 385, 164, 44).collidepoint(mx, my):
              theme_idx = i

          for i in range(3):
            cx = w // 2 + (i - 1) * 210
            if pygame.Rect(cx - 88, 478, 176, 44).collidepoint(mx, my):
              level_idx = i
              apply_window_for_level()

        elif screen_mode == "settings":
          m_track = pygame.Rect(w // 2 - 180, h // 2 - 55, 360, 12)
          e_track = pygame.Rect(w // 2 - 180, h // 2 + 45, 360, 12)
          back_btn = pygame.Rect(w // 2 - 90, h // 2 + 125, 180, 44)

          if back_btn.collidepoint(mx, my):
            screen_mode = "menu"
          elif m_track.inflate(16, 28).collidepoint(mx, my):
            dragging_slider = "music"
            music_volume = max(0.0, min(1.0, (mx - m_track.x) / m_track.w))
            schedule_audio_settings()
          elif e_track.inflate(16, 28).collidepoint(mx, my):
            dragging_slider = "effects"
            effects_volume = max(0.0, min(1.0, (mx - e_track.x) / e_track.w))
            schedule_audio_settings()

        else:
          esc_btn = pygame.Rect(arena.x, h - 44, 124, 30)
          snd_btn = pygame.Rect(arena.right - 124, h - 44, 124, 30)
          if esc_btn.collidepoint(mx, my):
            screen_mode = "menu"
          elif snd_btn.collidepoint(mx, my):
            toggle_audio()

      elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
        dragging_slider = None

      elif event.type == pygame.MOUSEMOTION and dragging_slider:
        mx, _ = event.pos
        track = pygame.Rect(w // 2 - 180, 0, 360, 12)
        val = max(0.0, min(1.0, (mx - track.x) / track.w))
        if dragging_slider == "music":
          music_volume = val
        elif dragging_slider == "effects":
          effects_volume = val
        schedule_audio_settings()

    # --- ЛОГІКА СТАНІВ ---
    if screen_mode == "countdown":
      update_paddle_position(arena, dt)
      ball_pos[0] = float(paddle_rect.centerx)
      ball_pos[1] = float(paddle_rect.top - 48)

      step_dur = 0.75 if countdown_idx < 3 else 0.55
      if t_now - countdown_timer >= step_dur:
        countdown_idx += 1
        countdown_timer = t_now
        if countdown_idx < len(countdown_steps):
          play_sound(countdown_steps[countdown_idx][2])
        else:
          screen_mode = "playing"

    elif screen_mode == "playing":
      update_paddle_position(arena, dt)

      ball_pos[0] += ball_vel[0]
      ball_pos[1] += ball_vel[1]
      ball_angle += 0.12

      trail.append((ball_pos[0], ball_pos[1]))
      if len(trail) > 10:
        trail.pop(0)

      if ball_pos[0] - ball_radius <= arena.x + 6:
        ball_pos[0] = arena.x + 6 + ball_radius
        ball_vel[0] = abs(ball_vel[0])
        play_sound("wall")
      elif ball_pos[0] + ball_radius >= arena.right - 6:
        ball_pos[0] = arena.right - 6 - ball_radius
        ball_vel[0] = -abs(ball_vel[0])
        play_sound("wall")

      if ball_pos[1] - ball_radius <= arena.y + 6:
        ball_pos[1] = arena.y + 6 + ball_radius
        ball_vel[1] = abs(ball_vel[1])
        play_sound("wall")

      if ball_pos[1] - ball_radius > arena.bottom:
        play_sound("miss")
        lives -= 1
        combo = 0
        trail.clear()
        if lives <= 0:
          screen_mode = "gameover"
        else:
          ball_pos[:] = [paddle_rect.centerx, paddle_rect.top - 48]
          spd = LEVELS[level_idx]["speed"]
          ang = random.uniform(-0.55, 0.55)
          ball_vel[:] = [spd * math.sin(ang), -spd * math.cos(ang)]

      ball_rect = pygame.Rect(
        int(ball_pos[0] - ball_radius),
        int(ball_pos[1] - ball_radius),
        ball_radius * 2,
        ball_radius * 2,
      )
      if ball_vel[1] > 0 and ball_rect.colliderect(paddle_rect):
        ball_pos[1] = paddle_rect.top - ball_radius
        offset = (ball_pos[0] - paddle_rect.centerx) / max(1.0, paddle_rect.w / 2)
        offset = max(-1.0, min(1.0, offset))
        spd = math.hypot(ball_vel[0], ball_vel[1])
        bounce_ang = offset * math.radians(58)
        ball_vel[0] = spd * math.sin(bounce_ang)
        ball_vel[1] = -abs(spd * math.cos(bounce_ang))
        combo = 0
        play_sound("paddle")

      for idx in range(len(bricks) - 1, -1, -1):
        b_rect, b_col = bricks[idx]
        if ball_rect.colliderect(b_rect):
          bx, by = b_rect.center
          bricks.pop(idx)
          ball_vel[1] *= -1
          play_sound("brick")

          combo += 1
          mult = max(1, 1 + combo // 2)
          score += 100 * mult
          if score > hi_score:
            hi_score = score

          for _ in range(12):
            ang = random.uniform(0, 2 * math.pi)
            spd = random.uniform(2.0, 6.0)
            sparks.append({
              "x": float(bx),
              "y": float(by),
              "vx": math.cos(ang) * spd,
              "vy": math.sin(ang) * spd,
              "life": 1.0,
              "col": b_col,
            })
          break

      if not bricks:
        screen_mode = "win"
        play_sound("win")

    for sp in sparks[:]:
      sp["x"] += sp["vx"]
      sp["y"] += sp["vy"]
      sp["life"] -= dt * 2.4
      if sp["life"] <= 0:
        sparks.remove(sp)

    # --- РЕНДЕРИНГ ---
    if screen_mode == "menu":
      win.fill(theme["bg"])
      grid_col = blend_rgb(theme["bg"], theme["border"], 0.14)
      for gx in range(0, w, 48):
        pygame.draw.line(win, grid_col, (gx, 0), (gx, h), 1)
      for gy in range(0, h, 48):
        pygame.draw.line(win, grid_col, (0, gy), (w, gy), 1)

      card_rect = pygame.Rect(42, 24, w - 84, h - 48)
      draw_chamfer_rect(
        win,
        card_rect,
        theme["accent"],
        theme["border"],
        cut=22,
        border_w=2,
        fill_color=blend_rgb(theme["bg"], theme["panel"], 0.85),
      )

      title_surf = font_title.render("NEON BREAKER", True, theme["accent"])
      win.blit(title_surf, (w // 2 - title_surf.get_width() // 2, 42))

      sub_surf = font_sm.render("SYNTHWAVE ARCADE PONG", True, theme["border"])
      win.blit(sub_surf, (w // 2 - sub_surf.get_width() // 2, 84))

      settings_btn = pygame.Rect(w - 235, 44, 166, 36)
      draw_glow_rect(
        win,
        settings_btn,
        theme["accent"],
        theme["border"],
        radius=10,
        border_w=2,
        fill_color=theme["panel"],
      )
      stxt = font_sm.render("НАЛАШТУВАННЯ", True, (248, 250, 252))
      win.blit(stxt, (settings_btn.centerx - stxt.get_width() // 2, settings_btn.centery - stxt.get_height() // 2))

      sec1 = font_sec.render("ДОШКА", True, theme["border"])
      win.blit(sec1, (w // 2 - sec1.get_width() // 2, 126))
      for i, (p_name, p_col, p_w) in enumerate(PADDLE_STYLES):
        cx = w // 2 + (i - 1) * 210
        selected = i == paddle_idx
        box = pygame.Rect(cx - 88, 155, 176, 70)
        draw_glow_rect(
          win,
          box,
          p_col if selected else (71, 85, 105),
          p_col if selected else (30, 41, 59),
          radius=12,
          border_w=2 if selected else 1,
          fill_color=theme["panel"] if selected else blend_rgb(theme["bg"], (20, 24, 38), 0.7),
        )
        vis_w = min(132, int(p_w * 0.85))
        p_sample = pygame.Rect(cx - vis_w // 2, 172, vis_w, 12)
        pygame.draw.rect(win, p_col if selected else (100, 116, 139), p_sample, border_radius=6)
        lbl = font_sm.render(p_name, True, (248, 250, 252) if selected else (148, 163, 184))
        win.blit(lbl, (cx - lbl.get_width() // 2, 194))

      sec2 = font_sec.render("М'ЯЧИК", True, theme["border"])
      win.blit(sec2, (w // 2 - sec2.get_width() // 2, 242))
      for i, (b_name, _, b_col) in enumerate(BALL_STYLES):
        cx = w // 2 + (i - 1) * 210
        selected = i == ball_idx
        box = pygame.Rect(cx - 88, 270, 176, 74)
        draw_glow_rect(
          win,
          box,
          b_col if selected else (71, 85, 105),
          b_col if selected else (30, 41, 59),
          radius=12,
          border_w=2 if selected else 1,
          fill_color=theme["panel"] if selected else blend_rgb(theme["bg"], (20, 24, 38), 0.7),
        )
        draw_ball(win, (cx, 294), 10, i, t_now * 2.5 if selected else 0.0)
        lbl = font_sm.render(b_name, True, (248, 250, 252) if selected else (148, 163, 184))
        win.blit(lbl, (cx - lbl.get_width() // 2, 314))

      sec3 = font_sec.render("ДИЗАЙН", True, theme["border"])
      win.blit(sec3, (w // 2 - sec3.get_width() // 2, 362))
      for i, th in enumerate(THEMES):
        cx = w // 2 + (i - 1.5) * 190
        selected = i == theme_idx
        box = pygame.Rect(cx - 82, 388, 164, 40)
        draw_glow_rect(
          win,
          box,
          th["accent"] if selected else (71, 85, 105),
          th["accent"] if selected else (30, 41, 59),
          radius=10,
          border_w=2 if selected else 1,
          fill_color=th["panel"] if selected else blend_rgb(theme["bg"], (20, 24, 38), 0.7),
        )
        pygame.draw.circle(win, th["accent"], (box.x + 18, box.centery), 6)
        lbl = font_sm.render(th["name"], True, (248, 250, 252) if selected else (148, 163, 184))
        win.blit(lbl, (box.x + 32, box.centery - lbl.get_height() // 2))

      sec4 = font_sec.render("РІВЕНЬ", True, theme["border"])
      win.blit(sec4, (w // 2 - sec4.get_width() // 2, 446))
      for i, lv in enumerate(LEVELS):
        cx = w // 2 + (i - 1) * 210
        selected = i == level_idx
        box = pygame.Rect(cx - 88, 472, 176, 40)
        draw_glow_rect(
          win,
          box,
          theme["accent"] if selected else (71, 85, 105),
          theme["accent"] if selected else (30, 41, 59),
          radius=10,
          border_w=2 if selected else 1,
          fill_color=theme["panel"] if selected else blend_rgb(theme["bg"], (20, 24, 38), 0.7),
        )
        lbl = font_sm.render(lv["name"], True, (248, 250, 252) if selected else (148, 163, 184))
        win.blit(lbl, (cx - lbl.get_width() // 2, box.centery - lbl.get_height() // 2))

      start_btn = pygame.Rect(w // 2 - 115, h - 108, 230, 50)
      draw_glow_rect(
        win,
        start_btn,
        theme["accent"],
        theme["pink"],
        radius=14,
        border_w=2,
        fill_color=blend_rgb(theme["panel"], theme["accent"], 0.22),
      )
      start_txt = font_hud_lg.render("СТАРТ", True, (255, 255, 255))
      win.blit(start_txt, (start_btn.centerx - start_txt.get_width() // 2, start_btn.centery - start_txt.get_height() // 2))

    elif screen_mode == "settings":
      win.fill(theme["bg"])
      card_rect = pygame.Rect(60, 40, w - 120, h - 80)
      draw_chamfer_rect(
        win,
        card_rect,
        theme["accent"],
        theme["border"],
        cut=20,
        border_w=2,
        fill_color=theme["panel"],
      )
      st_title = font_title.render("НАЛАШТУВАННЯ ЗВУКУ", True, theme["pink"])
      win.blit(st_title, (w // 2 - st_title.get_width() // 2, 95))

      m_track = pygame.Rect(w // 2 - 180, h // 2 - 55, 360, 12)
      e_track = pygame.Rect(w // 2 - 180, h // 2 + 45, 360, 12)
      draw_slider(win, m_track, music_volume, theme["accent"], font_btn, f"МУЗИКА: {round(music_volume * 100)}%")
      draw_slider(win, e_track, effects_volume, theme["border"], font_btn, f"ЗВУКОВІ ЕФЕКТИ: {round(effects_volume * 100)}%")

      back_btn = pygame.Rect(w // 2 - 95, h // 2 + 125, 190, 46)
      draw_glow_rect(win, back_btn, theme["accent"], theme["border"], radius=12, border_w=2, fill_color=theme["bg"])
      b_txt = font_btn.render("НАЗАД", True, (248, 250, 252))
      win.blit(b_txt, (back_btn.centerx - b_txt.get_width() // 2, back_btn.centery - b_txt.get_height() // 2))

    else:
      draw_synthwave_scene(win, arena, theme)

      s_lbl = font_hud_lg.render(f"SCORE: {score:05d}", True, theme["accent"])
      hi_lbl = font_sm.render(f"HI-SCORE: {hi_score:05d}", True, (203, 213, 225))
      st_lbl = font_sm.render(LEVELS[level_idx]["stage"], True, theme["border"])
      win.blit(s_lbl, (arena.x, 16))
      win.blit(hi_lbl, (arena.x, 44))
      win.blit(st_lbl, (arena.x, 64))

      hdr_box = pygame.Rect(w // 2 - 195, 10, 390, 72)
      draw_chamfer_rect(win, hdr_box, theme["border"], theme["pink"], cut=12, border_w=2, fill_color=theme["panel"])
      g_title = font_hud_lg.render("NEON BREAKER", True, theme["accent"])
      g_sub = font_sm.render("SYNTHWAVE ARCADE PONG", True, (226, 232, 240))
      win.blit(g_title, (hdr_box.centerx - g_title.get_width() // 2, hdr_box.y + 10))
      win.blit(g_sub, (hdr_box.centerx - g_sub.get_width() // 2, hdr_box.y + 42))

      mult = max(1, 1 + combo // 2)
      hearts = " ".join("♥" if i < lives else "♡" for i in range(3))
      m_lbl = font_hud_md.render(f"MULTIPLIER: x{mult}", True, theme["accent"])
      l_lbl = font_hud_md.render(f"LIVES: [{hearts}]", True, theme["pink"])
      f_lbl = font_sm.render(f"FPS: {max(1, round(clock.get_fps()))}", True, (148, 163, 184))
      win.blit(m_lbl, (arena.right - m_lbl.get_width(), 16))
      win.blit(l_lbl, (arena.right - l_lbl.get_width(), 40))
      win.blit(f_lbl, (arena.right - f_lbl.get_width(), 64))

      for b_rect, b_col in bricks:
        draw_brick(win, b_rect, b_col)

      b_col_cur = BALL_STYLES[ball_idx][2]
      for idx, (tx, ty) in enumerate(trail[:-1]):
        ratio = (idx + 1) / len(trail)
        r = max(3, int(ball_radius * ratio * 0.85))
        ts = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        pygame.draw.circle(ts, (*b_col_cur, int(110 * ratio)), (r, r), r)
        win.blit(ts, (int(tx - r), int(ty - r)))

      for sp in sparks:
        pygame.draw.circle(win, sp["col"], (int(sp["x"]), int(sp["y"])), max(2, int(sp["life"] * 5)))

      draw_paddle(win, paddle_rect, paddle_idx)
      draw_ball(win, ball_pos, ball_radius, ball_idx, ball_angle)

      esc_btn = pygame.Rect(arena.x, h - 44, 124, 30)
      mid_bar = pygame.Rect(w // 2 - 220, h - 44, 440, 30)
      snd_btn = pygame.Rect(arena.right - 124, h - 44, 124, 30)

      draw_glow_rect(win, esc_btn, theme["accent"], theme["border"], radius=7, border_w=1, fill_color=theme["panel"])
      draw_glow_rect(win, mid_bar, theme["border"], theme["accent"], radius=7, border_w=1, fill_color=theme["panel"])
      draw_glow_rect(win, snd_btn, theme["accent"], theme["border"], radius=7, border_w=1, fill_color=theme["panel"])

      esc_t = font_sm.render("[ESC] МЕНЮ", True, (248, 250, 252))
      win.blit(esc_t, (esc_btn.centerx - esc_t.get_width() // 2, esc_btn.centery - esc_t.get_height() // 2))

      ctl_t = font_sm.render("<<<<  РУКА  •  [ A ] / [ D ]  АБО  [ ← ] / [ → ]  >>>>", True, theme["accent"])
      win.blit(ctl_t, (mid_bar.centerx - ctl_t.get_width() // 2, mid_bar.centery - ctl_t.get_height() // 2))

      snd_str = "[S] ЗВУК: ВИМК" if audio_muted else f"[S] ЗВУК: {round(music_volume * 100)}%"
      snd_t = font_sm.render(snd_str, True, (248, 250, 252) if not audio_muted else (148, 163, 184))
      win.blit(snd_t, (snd_btn.centerx - snd_t.get_width() // 2, snd_btn.centery - snd_t.get_height() // 2))

      if screen_mode == "countdown" and countdown_idx < len(countdown_steps):
        c_txt, c_col, _ = countdown_steps[countdown_idx]
        pygame.draw.circle(win, c_col, arena.center, 68, width=3)
        rendered = font_count.render(c_txt, True, c_col)
        win.blit(rendered, (arena.centerx - rendered.get_width() // 2, arena.centery - rendered.get_height() // 2))

      elif screen_mode in ("gameover", "win"):
        overlay = pygame.Surface((arena.w, arena.h), pygame.SRCALPHA)
        overlay.fill((6, 4, 18, 185))
        win.blit(overlay, arena.topleft)

        pop_rect = pygame.Rect(arena.centerx - 240, arena.centery - 115, 480, 230)
        draw_chamfer_rect(
          win,
          pop_rect,
          theme["pink"] if screen_mode == "gameover" else theme["accent"],
          theme["border"],
          cut=18,
          border_w=2,
          fill_color=theme["panel"],
        )

        head_str = "GAME OVER" if screen_mode == "gameover" else "ПЕРЕМОГА!"
        head_col = theme["pink"] if screen_mode == "gameover" else (52, 211, 153)
        h_surf = font_title.render(head_str, True, head_col)
        win.blit(h_surf, (pop_rect.centerx - h_surf.get_width() // 2, pop_rect.y + 26))

        sc_surf = font_hud_md.render(f"SCORE: {score:05d}   •   HI-SCORE: {hi_score:05d}", True, theme["accent"])
        win.blit(sc_surf, (pop_rect.centerx - sc_surf.get_width() // 2, pop_rect.y + 84))

        tip1 = font_sm.render("НАТИСНИ [ENTER] АБО [SPACE] ДЛЯ РЕСТАРТУ", True, (248, 250, 252))
        tip2 = font_sm.render("НАТИСНИ [ESC] АБО [M], ЩОБ ПОВЕРНУТИСЯ В МЕНЮ", True, (148, 163, 184))
        win.blit(tip1, (pop_rect.centerx - tip1.get_width() // 2, pop_rect.y + 132))
        win.blit(tip2, (pop_rect.centerx - tip2.get_width() // 2, pop_rect.y + 162))

    pygame.display.flip()

  stop_audio()
  if hands is not None:
    hands.close()
  if cap is not None:
    cap.release()
  pygame.quit()


if __name__ == "__main__":
  main()