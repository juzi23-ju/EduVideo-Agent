"""Deterministic teaching illustrations. Distances and motion are schematic."""
import math
import random
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

TOPICS = {
    "solar": ("太阳系八大行星", "物理", ["太阳系", "八大行星", "行星公转"]),
    "quadratic": ("二次函数的图像", "数学", ["二次函数", "抛物线"]),
    "sine": ("正弦函数的图像", "数学", ["正弦函数", "正弦曲线", "y=sin(x)"]),
    "fall": ("自由落体运动", "物理", ["自由落体", "自由落下"]),
}
PLANETS = [
    ("水星", 11, "#b6a89f"), ("金星", 17, "#fac27e"),
    ("地球", 19, "#469ff5"), ("火星", 14, "#ee8359"),
    ("木星", 48, "#e8b286"), ("土星", 36, "#f6d995"),
    ("天王星", 26, "#76dae1"), ("海王星", 25, "#5474ff"),
]


def identify(text):
    return next((key for key, (_, _, words) in TOPICS.items()
                 if any(w in text.replace(" ", "").lower() for w in words)), None)


@lru_cache(None)
def font(size):
    for name in ("msyh.ttc", "simhei.ttf", "NotoSansCJK-Regular.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    raise ValueError("请安装微软雅黑或 Noto Sans CJK 字体")


@lru_cache(None)
def sky():
    im = Image.new("RGB", (1280, 720))
    d = ImageDraw.Draw(im)
    for y in range(720):
        t = math.sin(math.pi*y/720)
        d.line((0,y,1280,y), (10+int(7*t),19+int(16*t),42+int(27*t)))
    rng = random.Random(8)
    for _ in range(540):
        x,y = rng.randrange(1280),rng.randrange(720)
        d.point((x,y), rng.choice(("#879ebb","#405681","#304766")))
    return im


def sphere(draw,x,y,r,color,i):
    if i == 5:
        draw.ellipse((x-r*1.8,y-r*.42,x+r*1.8,y+r*.42),outline="#dec79d",width=4)
    draw.ellipse((x-r,y-r,x+r,y+r),fill=color)
    if i == 2:
        draw.polygon([(x-r*.8,y-r*.3),(x,y-r*.7),(x+r*.3,y),(x-r*.3,y+r*.7)],"#79d8bc")
    if i in (4,5):
        for f in (-.45,-.2,.22,.45):
            a=r*math.sqrt(1-f*f)*.95
            draw.line((x-a,y+r*f,x+a,y+r*f),"#bc8662",max(1,int(r*.09)))
    draw.arc((x-r,y-r,x+r,y+r),-55,132,fill="#06133255",width=max(2,int(r*.23)))
    draw.arc((x-r,y-r,x+r,y+r),188,262,fill="#ffffff77",width=max(1,int(r*.1)))
    if i == 5:
        draw.arc((x-r*1.8,y-r*.42,x+r*1.8,y+r*.42),0,180,fill="#fce5bd",width=4)


def draw_frame(key, t=None):
    im=sky().copy()
    d=ImageDraw.Draw(im,"RGBA")
    def label(x,y,text,size=26,color="#f3f6ff",anchor="mm"):
        d.text((x,y),text,fill=color,font=font(size),anchor=anchor)
    label(65,70,TOPICS[key][0],42,anchor="lm")
    d.line((65,120,1215,120),"#405274",2)
    accent="#70e6d2"
    if key=="solar":
        if t is None:
            label(1210,70,"距太阳由近到远  →",26,accent,"rm")
            d.line((0,356,1230,356),"#47608b",2)
            for r in range(160,94,-4):
                d.ellipse((-r-10,356-r,r-10,356+r),fill="#ffab3307")
            d.ellipse((-110,256,90,456),fill="#ffb549")
            label(36,356,"太阳",26,"#623611")
            for i,(name,r,color) in enumerate(PLANETS):
                x=175+141*i
                d.line((x,425,x,464),"#657899",2)
                sphere(d,x,356,r,color,i)
                label(x,501,name,30)
                label(x,554,f"0{i+1}",23,accent)
            label(640,655,"顺序示意图  ·  大小与距离不按比例，非实时位置",24,"#b0c3e0")
        else:
            x,y=468,407
            d.ellipse((x-21,y-21,x+21,y+21),fill="#ffb549")
            for i,(name,r,color) in enumerate(PLANETS):
                a,b=72+47*i,47+29*i
                d.ellipse((x-a,y-b,x+a,y+b),outline="#50688a",width=2)
                angle=math.tau*(.37*i-t*(8-i))
                sphere(d,x+a*math.cos(angle),y+b*math.sin(angle),5+r*.21,color,i)
                sphere(d,980,187+i*61,10,color,i)
                label(1010,187+i*61,name,26,anchor="lm")
            label(1210,70,"公转示意 · 非实际比例、周期或星历",23,accent,"rm")
    elif key=="fall":
        label(1210,70,"初速度为零 · 忽略空气阻力",24,accent,"rm")
        for i in range(5):
            y=177+26*i*i
            d.line((180,y,570,y),"#567496",2)
            label(650,y,str(i)+" s",22)
        sphere(d,370,177+416*(1 if t is None else t*t),18,accent,0)
        label(953,310,"h = ½ g t²",54,accent)
        label(953,406,"下落距离与时间的平方成正比",24)
        label(953,477,"g ≈ 9.8 m/s²",26)
    else:
        sine=key=="sine"
        cy=400 if sine else 580
        for x in range(140,1150,50):
            d.line((x,165,x,638),"#233e60")
        for y in range(180,640,50):
            d.line((110,y,1170,y),"#233e60")
        d.line((110,cy,1170,cy),"#afc7e9",3)
        d.line((640,160,640,638),"#afc7e9",3)
        label(1190,cy,"x");label(664,155,"y");label(620,cy+20,"0",20)
        label(1210,70,"y = sin(x)" if sine else "y = x²",36,accent,"rm")
        points=[(x,cy-(175*math.sin((x-640)*math.pi/250) if sine else ((x-640)/20)**2))
                for x in range(140 if sine else 240,1141 if sine else 1041)]
        end=len(points) if t is None else max(2,int(t*len(points)))
        d.line(points[:end],accent,6)
        sphere(d,*points[end-1],10,"#ffbd68",0)
        if sine:
            for i,mark in [(-2,"−2π"),(-1,"−π"),(1,"π"),(2,"2π")]:
                label(640+250*i,cy+30,mark,22)
    return im
