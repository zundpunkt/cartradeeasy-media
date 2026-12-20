#!/usr/bin/env python3
"""Builds a 1080x1920 CarTradeEasy caricature Reel from Gemini scene stills.

usage: build_reel.py SPEC.json OUT.mp4 [cover.jpg]
"""
import json, sys, os, subprocess, math
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
R = '/home/claude/reels'
F = {k: f'{R}/fonts/{v}' for k, v in dict(m8='Manrope-800.ttf', m7='Manrope-700.ttf', c7='Caveat-700.ttf').items()}
BURG, CREAM, ORANGE, INK = (106, 53, 64), (255, 246, 240), (224, 120, 50), (42, 26, 31)
SAFE_R = W - 260            # nothing readable in the right 260px (Instagram rail)
CX = 70 + (SAFE_R - 70) // 2  # centre of the readable area

def font(k, s): return ImageFont.truetype(F[k], s)

def wrap(d, text, f, maxw):
    words, lines, cur = text.split(), [], ''
    for w_ in words:
        t = (cur + ' ' + w_).strip()
        if d.textlength(t, font=f) <= maxw or not cur: cur = t
        else: lines.append(cur); cur = w_
    lines.append(cur); return lines

def bubble(text, kind='say'):
    """Caption bubble as RGBA. say = white bubble, title = burgundy pill, val = cream bubble in Caveat."""
    if kind == 'title':
        f, fg, bg, pad, maxw = font('m8', 56), CREAM, BURG, (36, 24), 730
        text = text.upper()
    elif kind == 'val':
        f, fg, bg, pad, maxw = font('c7', 82), BURG, CREAM, (38, 20), 720
    else:
        f, fg, bg, pad, maxw = font('m8', 56), INK, (255, 255, 255), (36, 24), 720
    tmp = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    lines = wrap(tmp, text, f, maxw)
    asc, desc = f.getmetrics(); lh = int((asc + desc) * 1.02)
    tw = max(tmp.textlength(l, font=f) for l in lines)
    bw, bh = int(tw + 2 * pad[0]), int(lh * len(lines) + 2 * pad[1])
    m = 30
    im = Image.new('RGBA', (bw + 2 * m, bh + 2 * m), (0, 0, 0, 0))
    sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m, m + 8, m + bw, m + bh + 8), 34, fill=(30, 12, 18, 110))
    im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((m, m, m + bw, m + bh), 34, fill=bg + (255,))
    y = m + pad[1]
    for l in lines:
        d.text((m + bw / 2, y), l, font=f, fill=fg, anchor='ma'); y += lh
    return np.array(im)

def cover_fit(img):
    h, w = img.shape[:2]; s = max(W / w, H / h)
    img = cv2.resize(img, (math.ceil(w * s), math.ceil(h * s)), interpolation=cv2.INTER_AREA)
    y0 = (img.shape[0] - H) // 2; x0 = (img.shape[1] - W) // 2
    return img[y0:y0 + H, x0:x0 + W]

def ken_burns(base, t, dur, zoom=(1.0, 1.07), focus=(0.5, 0.5)):
    p = t / dur; p = p * p * (3 - 2 * p)
    z = zoom[0] + (zoom[1] - zoom[0]) * p
    if t < 0.2: z *= 1 + 0.03 * (1 - t / 0.2)          # small punch-in on each cut
    cw, ch = W / z, H / z
    x0 = (W - cw) * focus[0]; y0 = (H - ch) * focus[1]
    M = np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]])
    return cv2.warpAffine(base, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

def over(dst, rgba, x, y, alpha=1.0):
    h, w = rgba.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if x1 <= x0 or y1 <= y0: return
    s = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = s[..., 3:4].astype(np.float32) / 255 * alpha
    d = dst[y0:y1, x0:x1].astype(np.float32)
    dst[y0:y1, x0:x1] = (d * (1 - a) + s[..., :3].astype(np.float32) * a).astype(np.uint8)

def pop(rgba, t):
    """scale 0.8->1 over 0.18s with a little overshoot"""
    if t >= 0.18: return rgba, 1.0
    p = t / 0.18; s = 0.8 + 0.25 * p - 0.05 * p * p
    h, w = rgba.shape[:2]
    return cv2.resize(rgba, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_LINEAR), min(1, p * 1.6)

def scrim():
    x = np.arange(W)[None, :].repeat(H, 0).astype(float); y = np.arange(H)[:, None].repeat(W, 1).astype(float)
    sm = lambda t: (lambda c: c * c * (3 - 2 * c))(np.clip(t, 0, 1))
    ax = sm((x - 840) / (W - 840))
    ay = np.where(y < 0.45 * H, sm((y - 0.25 * H) / (0.20 * H)), np.where(y > 0.90 * H, 1 - sm((y - 0.90 * H) / (0.10 * H)), 1.0))
    a = (0.60 * ax * ay)[..., None]
    return a, np.array((0x55, 0x28, 0x2F), np.float32)

def end_card(spec):
    """Burgundy end card, Val acting, real logo, Val line + tagline."""
    bg = Image.new('RGB', (W, H), BURG)
    d = ImageDraw.Draw(bg)
    # soft cream glow behind Val
    glow = Image.new('L', (W, H), 0); ImageDraw.Draw(glow).ellipse((CX - 420, 460, CX + 420, 1280), fill=70)
    bg.paste(Image.new('RGB', (W, H), (130, 70, 80)), mask=glow.filter(ImageFilter.GaussianBlur(120)))
    # Logo lockup: real wordmark + ".com" in Manrope ExtraBold, same colour, on the wordmark's baseline (Vin, Dec 20, 2026)
    logo = Image.open(f'{R}/assets/logo-cream.png'); lw = 500; sc_ = lw / logo.width
    logo = logo.resize((lw, int(logo.height * sc_)), Image.LANCZOS)
    fdot = font('m8', round(199.5 * sc_)); gap = round(14 * sc_)
    dw = ImageDraw.Draw(bg).textlength('.com', font=fdot)
    x0 = int(CX - (lw + gap + dw) / 2); ytop = 220
    bg.paste(logo, (x0, ytop), logo)
    ImageDraw.Draw(bg).text((x0 + lw + gap, ytop + round(192 * sc_)), '.com', font=fdot, fill=CREAM, anchor='ls')
    val = Image.open(f"{R}/assets/{spec.get('val', 'val-thumbs.png')}").convert('RGBA')
    vh = 760; val = val.resize((int(val.width * vh / val.height), vh), Image.LANCZOS)
    # cream die-cut outline like the stickers
    a = val.getchannel('A').filter(ImageFilter.MaxFilter(15))
    outline = Image.new('RGBA', val.size, CREAM + (255,)); outline.putalpha(a)
    vx, vy = CX - val.width // 2, 420
    bg.paste(outline, (vx, vy), outline); bg.paste(val, (vx, vy), val)
    f1, f2 = font('c7', 76), font('m8', 64)
    d.text((CX, 1230), 'Val, your CarTradeEasy Valet', font=f1, fill=ORANGE, anchor='ma')
    y = 1330
    for l in spec.get('tagline', 'gets dealers to bid|on your car.').split('|'):
        d.text((CX, y), l, font=f2, fill=CREAM, anchor='ma'); y += 78
    return np.array(bg)

def main(spec_path, out, cover=None):
    spec = json.load(open(spec_path))
    scenes = spec['scenes']
    bases = []
    for sc in scenes:
        if sc['img'] == 'END': bases.append(end_card(spec)); continue
        img = cv2.cvtColor(cv2.imread(sc['img']), cv2.COLOR_BGR2RGB)
        b = cover_fit(img)
        for ov in sc.get('overlays', []):       # e.g. Val composited into a scene
            o = Image.open(ov['png']).convert('RGBA'); hh = ov['h']
            o = o.resize((int(o.width * hh / o.height), hh), Image.LANCZOS)
            if ov.get('flip'): o = o.transpose(Image.FLIP_LEFT_RIGHT)
            a = o.getchannel('A').filter(ImageFilter.MaxFilter(11))
            ol = Image.new('RGBA', o.size, CREAM + (255,)); ol.putalpha(a)
            pb = Image.fromarray(b); pb.paste(ol, (ov['x'], ov['y']), ol); pb.paste(o, (ov['x'], ov['y']), o); b = np.array(pb)
        bases.append(b)
    caps = [[(c['t0'], c['t1'], bubble(c['text'], c.get('kind', 'say')), c.get('y', 300)) for c in sc.get('captions', [])] for sc in scenes]
    a, col = scrim()
    tmpd = f'{R}/work/frames_' + os.path.basename(out).split('.')[0]
    os.makedirs(tmpd, exist_ok=True)
    for f_ in os.listdir(tmpd): os.remove(os.path.join(tmpd, f_))
    n = 0; t_global = 0.0
    for sc, base, cl in zip(scenes, bases, caps):
        dur = sc['dur']; nf = round(dur * FPS)
        for i in range(nf):
            t = i / FPS
            fr = ken_burns(base, t, dur, (1.0, 1.035), (0.5, 0.45)) if sc['img'] == 'END' else ken_burns(base, t, dur, tuple(sc.get('zoom', (1.0, 1.07))), tuple(sc.get('focus', (0.5, 0.5))))
            for (t0, t1, bimg, y) in cl:
                if t0 <= t < t1:
                    im, al = pop(bimg, t - t0)
                    if t1 - t < 0.12: al *= (t1 - t) / 0.12
                    over(fr, im, CX - im.shape[1] // 2, y - im.shape[0] // 2 + bimg.shape[0] // 2 - bimg.shape[0] // 2, al)
            fr = (fr.astype(np.float32) * (1 - a) + col * a).astype(np.uint8)
            cv2.imwrite(f'{tmpd}/f{n:04d}.jpg', cv2.cvtColor(fr, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 94]); n += 1
        t_global += dur
    au = spec.get('audio')
    if au:
        ms = int(au.get('offset', 0) * 1000)
        ain = ['-i', au['file']]
        af = ['-filter_complex', f"[1:a]adelay={ms}|{ms},aresample=48000,pan=stereo|c0=c0|c1=c0,loudnorm=I=-14:TP=-1.5:LRA=11,apad[a]", '-map', '0:v', '-map', '[a]', '-shortest']
    else:
        ain = ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']; af = ['-shortest']
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', str(FPS), '-i', f'{tmpd}/f%04d.jpg', *ain, *af,
                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-movflags', '+faststart', out], check=True)
    if cover:
        cv2.imwrite(cover, cv2.imread(f'{tmpd}/f{spec.get("cover_frame", 20):04d}.jpg'), [cv2.IMWRITE_JPEG_QUALITY, 92])
    print('frames', n, 'seconds', n / FPS)

if __name__ == '__main__':
    main(*sys.argv[1:])
