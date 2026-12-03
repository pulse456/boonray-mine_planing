import QtQuick
import QtQuick3D
Node {
    id: palette
    property color bodyColor: "#d5a13e"
    property alias paint: enamel
    property alias metal: steel
    property alias darkMetal: frame
    property alias rubber: tyre
    property alias glass: window
    property alias spoil: earth
    property alias coal: coalMaterial
    Texture {id:dust;source:"textures/paint_dust.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
    Texture {id:rough;source:"textures/paint_roughness.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
    Texture {id:env;source:"textures/reflection_sky.png";mappingMode:Texture.Environment;generateMipmaps:true;mipFilter:Texture.Linear}
    Texture {id:rock;source:"textures/gravel_albedo.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
    PrincipledMaterial {id:enamel;baseColor:palette.bodyColor;baseColorMap:dust;roughness:.82;roughnessMap:rough;metalness:0;specularAmount:.22}
    PrincipledMaterial {id:steel;baseColor:"#818781";baseColorMap:dust;metalness:.50;roughness:.72}
    PrincipledMaterial {id:frame;baseColor:"#343b39";baseColorMap:dust;metalness:.25;roughness:.87}
    PrincipledMaterial {id:tyre;baseColor:"#262b29";baseColorMap:dust;metalness:0;roughness:.96}
    PrincipledMaterial {id:window;baseColor:"#233c48";metalness:0;roughness:.20;specularAmount:.45}
    PrincipledMaterial {id:earth;baseColor:"#9c8566";baseColorMap:rock;roughness:1;cullMode:Material.NoCulling}
    PrincipledMaterial {id:coalMaterial;baseColor:"#33352f";baseColorMap:rock;roughness:.93;cullMode:Material.NoCulling}
}
