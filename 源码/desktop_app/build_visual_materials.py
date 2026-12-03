"""Deterministic, seamless procedural material maps for the native renderer.

Visual illustration only. No downloaded photographs or measured geology.
"""
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter
from PIL import Image

folder=Path(__file__).parent/'qml/textures';folder.mkdir(exist_ok=True)
rng=np.random.default_rng(41016);size=512
yy,xx=np.mgrid[:size,:size]
def noise(sigma):
    n=gaussian_filter(rng.normal(size=(size,size)),sigma,mode='wrap')
    return n/max(float(n.std()),1e-8)
def maps(name,height,color):
    h=height/height.std();shade=np.clip(.83+.055*h,.55,1.)
    rgb=np.clip(shade[:,:,None]*np.asarray(color)[None,None,:],0,255).astype(np.uint8)
    Image.fromarray(rgb).save(folder/(name+'_albedo.png'))
    dx=(np.roll(h,-1,1)-np.roll(h,1,1))*.5
    dy=(np.roll(h,-1,0)-np.roll(h,1,0))*.5
    n=np.dstack([-dx*1.3,dy*1.3,np.ones_like(h)]);n/=np.maximum(np.linalg.norm(n,axis=2,keepdims=True),1e-8)
    Image.fromarray(np.clip((n*.5+.5)*255,0,255).astype(np.uint8)).save(folder/(name+'_normal.png'))
rock=.48*noise(.7)+.28*noise(3)+.22*noise(12)+.12*noise(36)
rock+=.2*np.sin(2*np.pi*(yy/size*22+.13*np.sin(xx/size*2*np.pi*3)))
maps('strata',rock,[255,250,239])
gravel=.65*noise(.6)+.26*noise(2)+.15*noise(9)
maps('gravel',gravel,[249,247,237])
(folder/'README.txt').write_text('程序生成的可平铺岩土及碎石材质。固定随机种子41016。用于显示，不代表现场实测地层、道路材质或粒径。无外部图像来源。',encoding='utf8')
print(folder)
