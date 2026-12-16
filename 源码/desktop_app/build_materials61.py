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
# New synthetic PBR maps. Four tyre paths with tread interruptions and loose edges.
u=xx/n;v=yy/n
layer=np.sin(2*np.pi*(v*4+.15*coarse+.14*np.sin(6.283*u)))
shade=np.clip(.86+.044*fine+.028*medium+.04*coarse+.037*broad+.028*layer,.50,1)
rgb('bench61.png',shade[:,:,None]*np.array([255,249,238]))
normal('bench61',height+.1*layer,.88)
rut=np.zeros_like(u);lug=rut.copy();rim=rut.copy()
for i,c in enumerate((.079,.419,.581,.921)):
 d=(u-c-.006*np.sin(2*np.pi*v+i)-.002*broad)/.046
 a=np.exp(-d**4)
 rut+=a
 rim+=np.exp(-((abs(d)-1.19)/.26)**2)
 lug+=a*np.clip(np.sin(2*np.pi*(v*63+.35*abs(d)+.04*medium)),0,1)
shade=np.clip(.91+.038*fine+.028*medium+.021*coarse+.034*broad-.148*rut-.077*lug+.04*rim,.4,1)
rgb('track61.png',shade[:,:,None]*np.array([255,243,223]))
normal('track61',.25*fine+.24*medium-1.7*rut-.59*lug+.34*rim,.96)
a=np.maximum(0,1-((u-.5)**2+(v-.5)**2)*4)**2*np.clip(.67+.10*coarse+.14*broad,0,1)
Image.fromarray(np.dstack([np.full_like(u,k) for k in (233,203,162)]+[255*a]).astype('uint8')).resize((192,192)).save(out/'dust61.png')
