import QtQuick
import QtQuick3D
Node {
    id: facility
    objectName:"facility_"+record.id
    required property var record
    property bool detailed:false
    property bool shovel:record.kind.indexOf("shovel")>=0
    position:Qt.vector3d(record.x,record.y,record.z)
    eulerRotation.y:record.heading || 0
    scale:record.yardSlot!==undefined ? Qt.vector3d(.115,.17,.11) :
          record.kind==="swap_station" ? Qt.vector3d(.18,.24,.16) : Qt.vector3d(.30,.30,.30)
    opacity:record.active ? 1 : .25
    Model {
        visible: facility.shovel || facility.record.kind==="spoil_dump"
        geometry: facility.record.kind==="coal_shovel" ? mineScene.coalGeometry : mineScene.spoilGeometry
        materials: PrincipledMaterial { vertexColorsEnabled:true; roughness:1; cullMode:Material.NoCulling }
    }
    Repeater3D {
        model:facility.record.kind==="coal_unload" && facility.detailed ? 1 : 0
        delegate:Node {
            Model {source:"#Cube";position:Qt.vector3d(0,2.4,-6);scale:Qt.vector3d(.019,.004,.085);eulerRotation.x:10;materials:m.darkMetal}
            Repeater3D {model:[-1,1];delegate:Node {
                required property real modelData
                property real side:modelData*.97
                StructuralBeam {a:Qt.vector3d(side,1.8,-10);b:Qt.vector3d(side,3.3,-2);thickness:.18;paint:"#355462"}
                StructuralBeam {a:Qt.vector3d(side,2.5,-10);b:Qt.vector3d(side,4,-2);thickness:.085;paint:"#eaba48"}
                Repeater3D {model:5;delegate:Node {
                    required property int index
                    x:parent.side; z:-10+index*2
                    StructuralBeam {a:Qt.vector3d(0,0,0);b:Qt.vector3d(0,2.5+index*.375,0);thickness:.12;paint:"#53707c"}
                }}
            }}
        }
    }
    IndustrialMaterials {id:m;bodyColor:facility.record.kind==="coal_unload" ? "#919a99" : "#b99e62"}
    Model {visible:!facility.detailed && (facility.shovel || facility.record.kind==="swap_station");geometry:facility.shovel ? equipmentMeshes.shovelLod : equipmentMeshes.stationLod;materials:PrincipledMaterial {baseColor:"#ffffff";vertexColorsEnabled:true;roughness:.87}pickable:true;property string facilityId:facility.record.id}
    Repeater3D {model:facility.shovel && facility.detailed ? 1 : 0;delegate:ElectricShovel {coal:facility.record.kind==="coal_shovel";progress:mineScene.workPhase[facility.record.id] ?? -1;facilityId:facility.record.id;detailed:facility.detailed}}
    Repeater3D {model:facility.record.kind==="swap_station" && facility.detailed ? 1 : 0;delegate:SwapStation {facilityId:facility.record.id}}
    Node {
        visible:facility.record.kind==="coal_unload"
        Model {geometry:equipmentMeshes.box;y:1.65;scale:Qt.vector3d(4.1,3,3.5);materials:m.metal;pickable:true;property string facilityId:facility.record.id}
        Model {source:"#Cube";y:3.25;scale:Qt.vector3d(.056,.002,.050);materials:m.darkMetal}
        Repeater3D {model:facility.detailed ? 9 : 4;delegate:Model {required property int index;source:"#Cube";position:Qt.vector3d(-2.4+index*(facility.detailed ? .6 : 1.5),3.43,0);scale:Qt.vector3d(.001,.0015,.043);materials:m.metal}}
        Repeater3D {model:[-1,1];delegate:Node {
            required property real modelData
            StructuralBeam {a:Qt.vector3d(modelData*2.7,3.3,-2.2);b:Qt.vector3d(modelData*2.7,4.3,-2.2);thickness:.07;paint:"#d6ae53"}
            StructuralBeam {a:Qt.vector3d(modelData*2.7,3.3,2.2);b:Qt.vector3d(modelData*2.7,4.3,2.2);thickness:.07;paint:"#d6ae53"}
            StructuralBeam {a:Qt.vector3d(modelData*2.7,4.3,-2.2);b:Qt.vector3d(modelData*2.7,4.3,2.2);thickness:.07;paint:"#d6ae53"}
        }}
        Model {source:"#Cube";position:Qt.vector3d(0,.8,2.9);eulerRotation.x:-15;scale:Qt.vector3d(.035,.003,.033);materials:m.metal}
    }
    Node {
        visible:facility.record.kind==="spoil_dump"
        Model {source:"#Cone";scale:Qt.vector3d(.06,.024,.046);materials:m.spoil;pickable:true;property string facilityId:facility.record.id}
        Model {source:"#Cube";position:Qt.vector3d(2,1.15,1.3);scale:Qt.vector3d(.002,.023,.002);materials:m.paint}
    }
    Node {
        visible:facility.record.kind==="parking"
        Repeater3D {model:[-3,-1,1,3];delegate:Model {required property real modelData;source:"#Cube";position:Qt.vector3d(modelData,.03,0);scale:Qt.vector3d(.001,.001,.055);materials:m.metal}}
        Model {geometry:equipmentMeshes.box;position:Qt.vector3d(-3,1.8,-2.2);scale:Qt.vector3d(2.2,3.4,1.8);materials:m.paint;pickable:true;property string facilityId:facility.record.id}
    }
}
