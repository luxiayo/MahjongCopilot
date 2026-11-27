""" locate the activity back button in a window screenshot via template matching"""
import sys
import numpy as np
from PIL import Image
from numpy.lib.stride_tricks import sliding_window_view

WIN = '/tmp/mc_win.png'
TPL = '/Users/luxiayo/.zcode/cli/image-cache/sess_3c8c9df0-9241-4c28-9761-cdbfce13d26a/image-b1ae42b07af38728674b61bf1675b2d1.png'

win = Image.open(WIN).convert('RGB')
tpl = Image.open(TPL).convert('RGB')
print('窗口:', win.size, '模板:', tpl.size)

DS = 4
w_s = np.asarray(win.resize((win.width // DS, win.height // DS), Image.LANCZOS), dtype=np.float32)
t_s = np.asarray(tpl.resize((tpl.width // DS, tpl.height // DS), Image.LANCZOS), dtype=np.float32)
print('降采样后:', w_s.shape, t_s.shape)

views = sliding_window_view(w_s, (t_s.shape[0], t_s.shape[1], t_s.shape[2]))
print('views:', views.shape)
diffs = np.abs(views - t_s).mean(axis=(-3, -2, -1)).squeeze()
print('diffs:', diffs.shape)
iy, ix = np.unravel_index(diffs.argmin(), diffs.shape)
print(f'粗匹配: 位置(降采样)=({ix},{iy}) diff={diffs[iy, ix]:.1f}')

# 精匹配: 全分辨率, 粗位置附近
pad = 12 * DS
x0 = max(0, ix * DS - pad)
y0 = max(0, iy * DS - pad)
t_full = np.asarray(tpl, dtype=np.float32)
region = np.asarray(win, dtype=np.float32)[y0:y0 + t_full.shape[0] + pad * 2, x0:x0 + t_full.shape[1] + pad * 2]
views_f = sliding_window_view(region, (t_full.shape[0], t_full.shape[1], t_full.shape[2]))
diffs_f = np.abs(views_f - t_full).mean(axis=(-3, -2, -1))
arg = diffs_f.argmin()
fy, fx, *_ = np.unravel_index(arg, diffs_f.shape)
fscore = float(diffs_f.flat[arg])
px, py = x0 + fx, y0 + fy
print(f'精匹配: diff={fscore:.1f} | 窗口retina像素左上=({px},{py})')
cx = (px + tpl.width // 2) // 2
cy = (py + tpl.height // 2) // 2
print(f'窗口点坐标中心: ({cx},{cy})  [chrome 高约 85px]')
vx, vy = cx, cy - 85
print(f'视口坐标: ({vx},{vy})  16x9: ({vx/1280*16:.2f}, {vy/720*9:.2f})')
