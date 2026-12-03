"""Original deterministic material/sign textures for V4.2; no external photos."""
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from scipy.ndimage import gaussian_filter

out=Path(__file__).parent/'qml/textures';out.mkdir(exist_ok=True)
rng=np.random.default_rng(417145);n=1024;yy,xx=np.mgrid[:n,:n]
def noise(sigma):
    a=gaussian_filter(rng.normal(size=(n,n)),sigma,mode='wrap');return a/max(a.std(),1e-9)
def normal(name,h,strength):
    dx=(np.roll(h,-1,1)-np.roll(h,1,1))*.5;dy=(np.roll(h,-1,0)-np.roll(h,1,0))*.5
    a=np.dstack([-strength*dx,strength*dy,np.ones_like(h)]);a/=np.maximum(np.linalg.norm(a,axis=2,keepdims=True),1e-8)
    Image.fromarray(np.clip((a*.5+.5)*255,0,255).astype(np.uint8)).save(out/(name+'_normal.png'))
def rgb(name,a):Image.fromarray(np.clip(a,0,255).astype(np.uint8)).save(out/name)
fine=noise(.7);medium=noise(3);coarse=noise(15);broad=noise(55)
height=.35*fine+.33*medium+.22*coarse+.1*broad
shade=np.clip(.86+.025*fine+.018*medium+.014*coarse,.65,1)
rgb('strata_albedo.png',shade[:,:,None]*np.array([253,248,232]));normal('strata',height,.65)
# Pebbles and compacted wheel paths in lateral u / longitudinal v coordinates.
stone=Image.new('F',(n,n),0);draw=ImageDraw.Draw(stone)
for _ in range(13500):
    x,y=rng.uniform(0,n,2);r=rng.uniform(.55,2.7);h=rng.uniform(.15,.65)
    for sx in [-n,0,n]:
        for sy in [-n,0,n]:
            if -r<x+sx<n+r and -r<y+sy<n+r:draw.ellipse((x+sx-r,y+sy-r*.65,x+sx+r,y+sy+r*.65),fill=h)
pebbles=gaussian_filter(np.asarray(stone),.6,mode='wrap')
wheel=np.exp(-((xx/n-.26)/.07)**2)+np.exp(-((xx/n-.74)/.07)**2)
streak=noise(9)*.008+gaussian_filter(rng.normal(size=(n,n)),(22,2),mode='wrap')*.04
roadshade=np.clip(.82+.045*fine+.035*medium+.12*pebbles+.05*wheel+streak,.55,1)
rgb('gravel_albedo.png',roadshade[:,:,None]*np.array([246,237,215]));normal('gravel',(.3*fine+1.3*pebbles)*(1-.4*wheel),.9)
rgb('gravel_roughness.png',np.repeat(np.clip(232+fine*7+pebbles*14,0,255)[:,:,None],3,axis=2))
# Mostly neutral dust modulation, with restrained scratches and grime patches.
grime=np.clip(.92+.02*noise(2)+.018*noise(18),.72,1.)
for _ in range(90):
    x=int(rng.integers(n));y=int(rng.integers(n));length=int(rng.integers(3,30))
    grime[y:y+1,x:min(n,x+length)]-=rng.uniform(.03,.12)
rgb('paint_dust.png',grime[:,:,None]*np.array([255,252,240]))
rgb('paint_roughness.png',np.repeat(np.clip(220+(1-grime)*140,0,255)[:,:,None],3,axis=2))
# Blurred environment reflection is an illustration, not a field panorama.
h,w=256,512;image=Image.new('RGB',(w,h));arr=np.zeros((h,w,3),np.float32)
for y in range(h):
    t=y/(h-1)
    if t<.52:arr[y,:,:]=np.array([102,137,163])*(1-t)+np.array([229,230,214])*t
    else:arr[y,:,:]=np.array([162,146,112])*(1-(t-.52)*.55)
Image.fromarray(arr.astype(np.uint8)).filter(ImageFilter.GaussianBlur(10)).save(out/'reflection_sky.png')
font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',72)
def sign(filename,title,subtitle,color=(31,56,66)):
    im=Image.new('RGB',(1024,256),(223,219,197));d=ImageDraw.Draw(im)
    d.rectangle((8,8,1015,247),outline=color,width=9)
    d.text((512,94),title,font=font,anchor='mm',fill=color)
    d.text((512,187),subtitle,font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',38),anchor='mm',fill=color)
    im.save(out/filename)
sign('station_badge.png','BATTERY SWAP','ELECTRIC HAULAGE')
sign('truck_badge.png','ELECTRIC 145','MINE OPERATIONS')
sign('shovel_badge.png','ELECTRIC SHOVEL','MINE OPERATIONS')
im=Image.new('RGB',(256,256),(222,188,66));d=ImageDraw.Draw(im)
d.polygon([(128,24),(232,218),(24,218)],fill=(35,39,34));d.polygon([(129,59),(96,135),(128,135),(110,187),(161,112),(132,112)],fill=(230,200,82));im.save(out/'electrical_warning.png')
(out/'README.txt').write_text('V4.2原创程序材质与通用设备标牌。固定随机种子417145。岩土、碎石、积尘、金属及环境反射为显示示意，不代表现场地质、测量道路粒径、设备厂家CAD或真实充电状态。无外部图像。',encoding='utf8')
print(out)
