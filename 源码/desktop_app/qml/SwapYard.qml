import QtQuick
import QtQuick3D

Node {
    id: yard
    required property var record
    position: Qt.vector3d(record.x || 0, record.y || 0, record.z || 0)
    eulerRotation.y: record.heading || 0
    visible: record.slots === 5

    component Surface: Model {
        id: slab
        required property real span
        required property real depth
        property real height: .025
        property color tint: "#666e73"
        source: "#Cube"
        scale: Qt.vector3d(span/100, height/100, depth/100)
        materials: PrincipledMaterial { baseColor: slab.tint; roughness: .94 }
    }

    Surface { span: 15.1; depth: 7.7; height: .25; y: -.09; tint: "#989183" }
    Surface { span: 14.8; depth: 7.42; y: .046; tint: "#717575" }
    Surface { span: 14.2; depth: 1.22; z: -2.56; y: .066; tint: "#515b61" }
    Surface { span: 14.2; depth: 1.36; z: 2.53; y: .067; tint: "#566065" }
    Surface { span: 14.25; depth: .037; z: -3.20; y: .090; tint: "#e6ba58" }
    Surface { span: 14.25; depth: .037; z: 3.22; y: .090; tint: "#e6ba58" }
    Repeater3D {
        model: yard.record.connectors || []
        delegate: Node {
            id: ramp
            required property var modelData
            property real length: Math.hypot(modelData.x2-modelData.x1,modelData.z2-modelData.z1)
            x: (modelData.x1+modelData.x2)*.5
            z: (modelData.z1+modelData.z2)*.5
            eulerRotation.y: Math.atan2(modelData.x2-modelData.x1,modelData.z2-modelData.z1)*180/Math.PI
            Surface { span: 1.12; depth: ramp.length+.15; y: .050; tint: "#5e6565" }
            Surface { span: .036; depth: ramp.length; x: -.51; y: .073; tint: "#e3ce8a" }
            Surface { span: .036; depth: ramp.length; x: .51; y: .073; tint: "#e3ce8a" }
        }
    }
    Repeater3D {
        model: 5
        delegate: Node {
            required property int index
            x: -5.6+index*2.8
            Surface { span: 1.70; depth: 3.6; z: -.65; y: .077; tint: "#868b88" }
            Surface { span: .045; depth: 3.7; x: -.83; z: -.46; y: .092; tint: "#e5ce92" }
            Surface { span: .045; depth: 3.7; x: .83; z: -.46; y: .092; tint: "#e5ce92" }
            Surface { span: 1.62; depth: .075; z: 1.04; y: .089; tint: "#ece0ae" }
            Surface { span: .095; depth: .76; z: 1.63; y: .090; tint: "#e1dece" }
            Surface { span: .29; depth: .07; z: 1.30; y: .092; tint: "#e1dece" }
            Surface { span: .10; depth: .10; height: .33; x: -.89; z: 1.18; y: .23; tint: "#e4a635" }
            Surface { span: .10; depth: .10; height: .33; x: .89; z: 1.18; y: .23; tint: "#e4a635" }
            Surface { span: .085; depth: .085; height: 1.14; x: 1.12; z: -3.40; y: .61; tint: "#535e66" }
            Surface { span: .33; depth: .19; height: .09; x: 1.03; z: -3.38; y: 1.19; tint: "#d8d8cb" }
        }
    }
    Repeater3D {
        model: 12
        delegate: Node {
            required property int index
            x: -6.6+index*1.2
            Surface { span: .58; depth: .05; z: 2.53; y: .089; tint: "#e2dcc4" }
            Surface { span: .58; depth: .05; z: -2.56; y: .089; tint: "#e2dcc4" }
        }
    }
    Surface { span: 1.0; depth: .68; height: .53; x: 7.0; z: 3.13; y: .30; tint: "#d8d6bf" }
    Surface { span: 1.10; depth: .79; height: .10; x: 7.0; z: 3.13; y: .59; tint: "#345366" }
    Surface { span: .61; depth: .02; height: .20; x: 7.0; z: 3.48; y: .38; tint: "#597988" }

    Surface { span:15.12; depth:1.3; z:-4.27; height:.3; y:-.082; tint:"#727e80" }
    Repeater3D {
        model:yard.visible ? 5 : 0
        delegate:Node {
            required property int index
            x:-5.6+index*2.8; z:-4.25
            Surface {span:2.52;depth:.88;height:.13;y:.14;tint:"#bdbbb1"}
            Surface {span:2.3;depth:.68;height:.68;y:.52;tint:"#234556"}
            Surface {span:2.42;depth:.78;height:.08;y:.90;tint:"#a7bbc0"}
            Surface {span:2.3;depth:.04;height:.07;y:.79;z:.35;tint:"#37cab7"}
            Repeater3D {model:6;delegate:Node {
                required property int index
                x:-.93+index*.37
                Surface {span:.32;depth:.042;height:.48;y:.47;z:.35;tint:"#c4cfd1"}
                Surface {span:.19;depth:.02;height:.10;y:.57;z:.38;tint:"#42545c"}
            }}
            Surface {span:.06;depth:.06;height:1.95;y:1.02;x:-1.25;tint:"#415363"}
            Surface {span:.42;depth:.22;height:.09;y:2;x:-1.25;tint:"#e7ebea"}
        }
    }
    Repeater3D { model:yard.visible ? 6 : 0; delegate: Node {
        required property int index
        x:-7+index*2.8
        Surface {span:.73;depth:1.62;height:.1;z:.24;y:.13;tint:"#dbad42"}
        Repeater3D {model:6;delegate:Surface {required property int index;span:.66;depth:.115;height:.018;y:.19;z:-.38+index*.25;eulerRotation.y:-13;tint:"#343c42"}}
    }}
}
