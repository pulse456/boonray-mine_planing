import QtQuick
import QtQuick3D
Node {
    id: shovel
    property bool coal:false
    property real progress:-1
    property real phase:progress<0 ? 0 : (progress*4)%1
    function ease(a,b){let v=Math.max(0,Math.min(1,(phase-a)/(b-a)));return v*v*(3-2*v)}
    property real lift:ease(.06,.38)-ease(.81,1)
    property real slew:ease(.24,.53)-ease(.72,.97)
    property real pour:ease(.52,.61)-ease(.69,.76)
    property real reach:7.6+.5*lift
    property real up:1.48+4.3*lift
    required property string facilityId
    property bool detailed:false
    IndustrialMaterials {id:m;bodyColor:"#cfa548"}
    Repeater3D {model:[-1.65,1.65];delegate:Node {
        required property real modelData
        x:modelData
        Model {geometry:equipmentMeshes.crawler;materials:m.darkMetal;pickable:true;property string facilityId:shovel.facilityId}
        Repeater3D {model:shovel.detailed ? 5 : 0;delegate:Model {required property int index;source:"#Cylinder";eulerRotation.z:90;position:Qt.vector3d(0,.55,-1.35+index*.675);scale:Qt.vector3d(.008,.010,.008);materials:m.metal}}
    }}
    Node {
    eulerRotation.y:shovel.progress<0 ? 0 : 53-143*shovel.slew
    Model {source:"#Cylinder";y:1.27;scale:Qt.vector3d(.037,.007,.037);materials:m.metal;pickable:true;property string facilityId:shovel.facilityId}
    Model {geometry:equipmentMeshes.box;position:Qt.vector3d(0,2.32,-.85);scale:Qt.vector3d(4.3,2.0,3.45);materials:m.paint;pickable:true;property string facilityId:shovel.facilityId}
    Model {geometry:equipmentMeshes.box;position:Qt.vector3d(0,1.48,-.4);scale:Qt.vector3d(5.4,.23,4.8);materials:m.metal}
    Model {geometry:equipmentMeshes.box;position:Qt.vector3d(-1.8,2.8,1.2);scale:Qt.vector3d(1.65,1.55,1.75);materials:m.paint;pickable:true;property string facilityId:shovel.facilityId}
    Model {source:"#Cube";position:Qt.vector3d(-1.8,3.02,2.09);scale:Qt.vector3d(.013,.010,.0006);materials:m.glass}
    Model {source:"#Cube";position:Qt.vector3d(-2.64,3.02,1.2);scale:Qt.vector3d(.0006,.010,.014);materials:m.glass}
    Model {geometry:equipmentMeshes.box;position:Qt.vector3d(-1.8,3.65,1.2);scale:Qt.vector3d(1.95,.14,2.1);materials:m.paint}
    // Twin lattice chords, diagonal bracing and A-frame suspension.
    Repeater3D {model:[-1,1];delegate:Node {
        required property real modelData
        StructuralBeam {a:Qt.vector3d(modelData*.76,2.1,1);b:Qt.vector3d(modelData*.55,8.2,6.1);thickness:.24;paint:"#cda342"}
        StructuralBeam {a:Qt.vector3d(modelData*.8,2.0,-2.15);b:Qt.vector3d(modelData*.6,5.3,-.9);thickness:.19;paint:"#727b73"}
        StructuralBeam {a:Qt.vector3d(modelData*.6,5.3,-.9);b:Qt.vector3d(modelData*.55,8.2,6.1);thickness:.065;paint:"#333c3b"}
        StructuralBeam {a:Qt.vector3d(modelData*.55,8.2,6.1);b:Qt.vector3d(modelData*.72,shovel.up+1.66,shovel.reach);thickness:.045;paint:"#343a39"}
    }}
    Repeater3D {model:shovel.detailed ? 9 : 4;delegate:StructuralBeam {
        required property int index
        property int total:shovel.detailed ? 9 : 4
        property real t:index/total
        a:Qt.vector3d(-.76+.21*t,2.1+6.1*t,1+5.1*t)
        b:Qt.vector3d(.76-.21*(t+1/total),2.1+6.1*(t+1/total),1+5.1*(t+1/total))
        thickness:.08;paint:"#9a854e"
    }}
    StructuralBeam {a:Qt.vector3d(-.45,4.3,2.85);b:Qt.vector3d(-.45,shovel.up+1.4,shovel.reach);thickness:.28;paint:"#7c8279"}
    StructuralBeam {a:Qt.vector3d(.45,4.3,2.85);b:Qt.vector3d(.45,shovel.up+1.4,shovel.reach);thickness:.28;paint:"#7c8279"}
    Model {geometry:equipmentMeshes.bucket;position:Qt.vector3d(0,shovel.up,shovel.reach);eulerRotation.x:8+57*shovel.pour;materials:m.metal;pickable:true;property string facilityId:shovel.facilityId}
    Repeater3D {model:shovel.detailed ? 1 : 0;delegate:Node {
        Repeater3D {model:[-1,1];delegate:Node {
            id:sideRails
            required property real modelData
            Repeater3D {model:4;delegate:Node {
                required property int index
                property real stepZ:-2.65+index*1.22
                StructuralBeam {a:Qt.vector3d(sideRails.modelData*2.66,1.6,stepZ);b:Qt.vector3d(sideRails.modelData*2.66,2.55,stepZ);thickness:.06;paint:"#d9b752"}
            }}
            StructuralBeam {a:Qt.vector3d(modelData*2.66,2.55,-2.65);b:Qt.vector3d(modelData*2.66,2.55,1.0);thickness:.06;paint:"#d9b752"}
        }}
        Repeater3D {model:8;delegate:Model {required property int index;source:"#Cube";position:Qt.vector3d(-1.6+index*.46,2.42,-2.59);scale:Qt.vector3d(.002,.011,.0007);materials:m.darkMetal}}
        Repeater3D {model:6;delegate:Model {required property int index;source:"#Cube";position:Qt.vector3d(2.7,.18+index*.23,-1.4);scale:Qt.vector3d(.008,.001,.005);materials:m.metal}}
        Model {source:"#Cylinder";position:Qt.vector3d(0,8.2,6.1);eulerRotation.z:90;scale:Qt.vector3d(.009,.014,.009);materials:m.darkMetal}
        Model {source:"#Rectangle";position:Qt.vector3d(0,2.38,-2.61);eulerRotation.y:180;scale:Qt.vector3d(.027,.008,.01);materials:PrincipledMaterial {baseColorMap:Texture {source:"textures/shovel_badge.png"}roughness:.85}}
    }}

    Repeater3D {
        model:shovel.progress>=0 && shovel.phase>.56 && shovel.phase<.72 ? 32 : 0
        delegate:Model {
            required property int index
            property real f:Math.max(0,Math.min(1,(shovel.phase-.56-index*.003)/.065))
            visible:f>0 && f<1
            source:"#Cube"; scale:Qt.vector3d(.003,.002,.003)
            position:Qt.vector3d(Math.sin(index*13)*.85,shovel.up-2.73*f*f,shovel.reach+.6*Math.cos(index))
            eulerRotation.x:170*f+index
            materials:shovel.coal ? m.coal : m.spoil
        }
    }
    }
}
