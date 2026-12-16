import QtQuick
import QtQuick3D

Node {
    id: truck
    objectName: "truck_" + record.id
    required property var record
    property bool chosen: false
    property bool socColors: false
    property bool detailed: false
    readonly property color statusColor: socColors
        ? (record.soc < 25 ? "#ec6b44" : record.soc < 50 ? "#edbc4a" : "#58b995")
        : (record.loaded ? "#e98c2a" : "#f1cc54")

    position: Qt.vector3d(record.x, record.y - .015, record.z)
    eulerRotation.y: record.heading
    scale: record.inYard ? Qt.vector3d(.105,.14,.105) : Qt.vector3d(.24,.24,.24)
    IndustrialMaterials { id: material; bodyColor: "#d2d7d4" }

    Model {
        visible: !truck.detailed
        geometry: equipmentMeshes.truckLod
        materials: PrincipledMaterial { baseColor: "#ffffff"; vertexColorsEnabled: true; roughness: .78; cullMode: Material.NoCulling }
        pickable: true
        property string vehicleId: truck.record.id
    }
    Model {
        visible: truck.detailed
        geometry: equipmentMeshes.truckDetail
        materials: PrincipledMaterial { baseColor: "#ffffff"; vertexColorsEnabled: true; roughness: .72; cullMode: Material.NoCulling }
        pickable: true
        property string vehicleId: truck.record.id
    }
    property bool effects:true
    property real t:Math.max(0,Math.min(1,record.phase || 0))
    property bool tipping:record.state==="dumping" || record.state==="unloading"
    property bool rolling:["loaded_haul","to_loader","to_swap","returning"].indexOf(record.state)>=0 && !(record.trafficKind || "").endsWith("_wait") && record.trafficKind!=="breakdown"
    function ease(a,b){let u=Math.min(1,Math.max(0,(t-a)/(b-a)));return u*u*(3-2*u)}
    property real raiseBox:tipping ? ease(.1,.46)-ease(.69,.94) : 0
    property real fillLevel:tipping ? 1-ease(.28,.64) : record.state==="loading" ? (Math.floor(t*4)+Math.min(1,Math.max(0,((t*4)%1-.57)/.13)))/4 : record.loaded ? 1 : 0
    Node {
        position:Qt.vector3d(0,2.56,-4.1)
        eulerRotation.x:-48*truck.raiseBox
        Model {
            geometry:equipmentMeshes.tipBox
            position:Qt.vector3d(0,-2.48,4.08)
            scale:Qt.vector3d(.91,1.19,1.29)
            materials:material.paint
            pickable:true;property string vehicleId:truck.record.id
        }
        Model {
            visible:truck.fillLevel>.01
            geometry:equipmentMeshes.load
            position:Qt.vector3d(0,.24-2.72*truck.fillLevel,4.1-(truck.tipping ? (1-truck.fillLevel)*.85 : 0))
            scale:Qt.vector3d(.91,1.19*truck.fillLevel,1.29)
            materials:truck.record.material==="coal" ? material.coal : material.spoil
            pickable:true;property string vehicleId:truck.record.id
        }
    }
    Repeater3D {
        model:truck.detailed && truck.tipping ? [-1,1] : []
        delegate:StructuralBeam {
            required property real modelData
            a:Qt.vector3d(modelData*.91,1.52,-1.15)
            b:Qt.vector3d(modelData*.91,2.56+4.7*Math.sin(truck.raiseBox*.838),-4.1+4.7*Math.cos(truck.raiseBox*.838))
            thickness:.29;paint:"#adbbc2"
        }
    }
    Repeater3D {
        model:truck.detailed && truck.tipping && truck.t>.275 && truck.t<.69 ? 58 : 0
        delegate:Model {
            required property int index
            property real f:Math.max(0,Math.min(1,(truck.t-.275-index*.0054)/.095))
            visible:f>0 && f<1
            position:Qt.vector3d(Math.sin(index*8.6)*1.8,3.17-3*f*f,-5.7-2.1*f-.31*Math.cos(index))
            eulerRotation:Qt.vector3d(300*f,index*11,90*f)
            source:"#Cube";scale:Qt.vector3d(.004,.003,.0038)
            materials:truck.record.material==="coal" ? material.coal : material.spoil
        }
    }
    // A bounded pool of translucent dust sprites driven entirely by archive time.
    Repeater3D {
        model:truck.effects && truck.detailed && (truck.rolling || (truck.tipping && truck.t>.29 && truck.t<.76)) ? 12 : 0
        delegate:Model {
            required property int index
            property real age:((truck.record.clockSec || 0)*.41+index/12)%1
            property real size:.019+.055*age
            source:"#Rectangle";castsShadows:false;receivesShadows:false
            position:Qt.vector3d((index%2?1:-1)*(1.75+.6*age)+Math.sin(index*7)*age,.72+2.3*age,(truck.tipping ? -6 : -3.6)-age*(truck.tipping ? 2 : 13))
            eulerRotation:Qt.vector3d(-28,(index%3)*60,37*index)
            scale:Qt.vector3d(size,size,1)
            opacity:.47*Math.sin(age*3.14159)
            materials:PrincipledMaterial {
                lighting:PrincipledMaterial.NoLighting
                alphaMode:PrincipledMaterial.Blend
                cullMode:Material.NoCulling
                baseColorMap:Texture {source:"textures/dust61.png"}
            }
        }
    }
    Model {
        source: "#Cube"
        position: Qt.vector3d(0, 1.73, 5.13)
        scale: Qt.vector3d(.032, .0018, .0007)
        materials: PrincipledMaterial { baseColor: truck.statusColor; roughness: .66 }
    }
    Model {
        visible: truck.chosen
        geometry: equipmentMeshes.ring
        scale: Qt.vector3d(1.37, 1, 2.07)
        y: -.07
        materials: PrincipledMaterial { baseColor: "#68ccc7"; roughness: 1 }
    }
}
