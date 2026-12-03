import QtQuick
import QtQuick3D

Model {
    property vector3d a:Qt.vector3d(0,0,0)
    property vector3d b:Qt.vector3d(0,1,0)
    property real thickness:.09
    property color paint:"#6b7473"
    property vector3d delta:Qt.vector3d(b.x-a.x,b.y-a.y,b.z-a.z)
    property real span:Math.max(.0001,Math.sqrt(delta.x*delta.x+delta.y*delta.y+delta.z*delta.z))
    property real radial:Math.sqrt(delta.x*delta.x+delta.z*delta.z)
    property real c:Math.sqrt(Math.max(0,(1+delta.y/span)/2))
    property real s:Math.sqrt(Math.max(0,(1-delta.y/span)/2))
    source:"#Cylinder"
    position:Qt.vector3d((a.x+b.x)/2,(a.y+b.y)/2,(a.z+b.z)/2)
    rotation:radial>.00001 ? Qt.quaternion(c,delta.z/radial*s,0,-delta.x/radial*s) : Qt.quaternion(c,s,0,0)
    scale:Qt.vector3d(thickness/100,span/100,thickness/100)
    materials:PrincipledMaterial {baseColor:parent.paint;metalness:.35;roughness:.68}
}
