import QtQuick
import QtQuick3D

Node {
    id: station
    required property string facilityId
    Model {
        geometry: equipmentMeshes.stationDetail
        materials: PrincipledMaterial { baseColor: "#ffffff"; vertexColorsEnabled: true; roughness: .74 }
        pickable: true
        property string facilityId: station.facilityId
    }
}
