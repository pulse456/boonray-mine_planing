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
    Model {
        visible: truck.record.loaded
        geometry: equipmentMeshes.load
        position.y: .08
        scale: Qt.vector3d(.91, 1.19, 1.29)
        materials: truck.record.material === "coal" ? material.coal : material.spoil
        pickable: true
        property string vehicleId: truck.record.id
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
