"""Surgical, package-preserving update of the paper's energy methodology."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from copy import deepcopy
from lxml import etree as E
import hashlib,json

W=Path(__file__).resolve().parent
SOURCE=W.parent/'paper/final/面向纯电动矿用运输车辆的、具备学习增强与安全防护机制的自适应微批次清空策略830.docx'
TARGET=SOURCE.with_name(SOURCE.stem+'_能耗联合标定修订_20261022.docx')
WNS='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
MNS='http://schemas.openxmlformats.org/officeDocument/2006/math'
ns={'w':WNS,'m':MNS}
def w(t):return '{'+WNS+'}'+t
def m(t):return '{'+MNS+'}'+t
def sha(b):return hashlib.sha256(b).hexdigest()
def text(p):return ''.join(p.itertext())

def set_text(p,s):
    rp=deepcopy(p.find('.//w:rPr',ns))
    for x in list(p):
        if x.tag!=w('pPr'):p.remove(x)
    r=E.SubElement(p,w('r'))
    if rp is not None:r.append(rp)
    E.SubElement(r,w('t')).text=s

def mr(s):
    r=E.Element(m('r'));E.SubElement(r,m('t')).text=s;return r
def sub(s,i):
    q=E.Element(m('sSub'));E.SubElement(q,m('e')).append(mr(s));E.SubElement(q,m('sub')).append(mr(i));return q
def sup(s,i):
    q=E.Element(m('sSup'));E.SubElement(q,m('e')).append(mr(s));E.SubElement(q,m('sup')).append(mr(i));return q
def mathpara(base,parts):
    p=deepcopy(base)
    for x in list(p):
        if x.tag!=w('pPr'):p.remove(x)
    pp=p.find(w('pPr'))
    if pp is None:pp=E.SubElement(p,w('pPr'))
    jc=pp.find(w('jc'))
    if jc is None:jc=E.SubElement(pp,w('jc'))
    jc.set(w('val'),'center')
    om=E.SubElement(p,m('oMathPara'));eq=E.SubElement(om,m('oMath'))
    for v in parts:eq.append(mr(v) if isinstance(v,str) else v)
    return p

def main():
    original=SOURCE.read_bytes()
    with ZipFile(SOURCE) as z:parts={n:z.read(n) for n in z.namelist()}
    root=E.fromstring(parts['word/document.xml']);body=root.find(w('body'));ps=body.findall(w('p'))
    assert ''.join(ps[94].xpath('.//w:t/text()',namespaces=ns))=='Segment-level travel and SOC queries'
    base=ps[110];heading=ps[94]
    set_text(ps[94],'Segment queries and operating-condition energy calibration')
    set_text(ps[98],
      'The frozen reference table used by the original dispatch experiments prioritizes GPS-derived segment speeds and task-level SOC loss per kilometer. Task-level losses are assigned to supported segment-direction-task-payload groups and mapped to the configured truck classes. Missing states use reverse-direction inference, payload inference, truck-class scaling, and formula completion. The following completion operators document this reference implementation; the aggregate calibration and independent validation presented subsequently use a separate, versioned parameter set.')
    set_text(ps[110],
      'Each query row stores both SOC percentage points per kilometer and the length-integrated segment demand. Route demand is the sum of integrated values, so segment length is not applied twice. Energy in kWh is a capacity-based conversion rather than independent meter data. Provenance distinguishes supported estimates, related-state inference, and configured completion. The reference table has a nonnegative planning floor. The updated aggregate model instead retains signed net changes during calibration and validation, and applies a nonnegative floor only when publishing conservative dispatch queries. These two prediction definitions are evaluated separately.')
    set_text(ps[112],
      'The reference-table coverage counts describe the earlier reconstruction: 3,353 of 5,710 segments receive moving GPS observations, 2,800 have retained calibration groups, and the remaining 2,910 use formula-completed operating states. Figure 3 and Tables 1–2 retain this provenance meaning. They are not counts of independently measured slice-level energy labels. The updated calibration below pools operating conditions over longer observations and does not treat the number of slices as the number of independent energy measurements.')
    def para(s,template=base):
        p=deepcopy(template);set_text(p,s);return p
    additions=[
      para('Aggregate calibration from continuous operating intervals',heading),
      para('Short road slices provide spatial indexing, but their endpoint SOC differences are often too small relative to the telemetry resolution to identify energy demand reliably. The updated method therefore separates the calculation scale from the observation scale: approximately 30-m slices describe roads, while continuous intervals of at least 0.5 km supply aggregate SOC labels. The same task and vehicle identities are retained through cleaning, interval construction, parameter fitting, and evaluation.'),
      para('The historical dataset contains 10 vehicles. A task is retained when its valid observations cover at least 90% of its time span, both boundary gaps are at most 60 s, the maximum internal gap is at most 60 s, and travel distance is at least 0.5 km. The odometer-to-GPS distance ratio must lie between 0.5 and 2.0, and matched-distance coverage must be at least 80%. Apparent service-related SOC resets are excluded from the transport calibration. These shared conditions yield 10,368 eligible tasks and 73,963 non-overlapping longer intervals. Small SOC increases are retained for signed net-change analysis rather than automatically classified as regeneration.'),
      para('Operating conditions combine empty or loaded travel, forward or reverse direction, and four grade classes: downhill below −2%, uphill above 2%, flat within these bounds, and unknown. This gives 16 shared coefficients rather than one free coefficient for every slice. Effective grade is estimated over an approximately 150-m neighborhood using training-period altitude profiles or checked map elevations. Missing elevation remains unknown. For interval i, y denotes its observed net SOC decrease and D contains its traveled kilometers in each condition; the aggregate observation model is'),
      mathpara(base,[sub('y','i'),' = ',sub('∑','k'),sub('D','ik'),sub('r','k'),' + ',sub('ε','i')]),
      para('The starting estimate is the positive task-rate mean for the corresponding payload state. A condition-specific median rate is shrunk toward this payload mean with weight n/(n+20), where n is the number of supporting training tasks. With the resulting prior vector r0, the joint estimate is the ridge solution below, followed by coefficient clipping to [−5,30] SOC percentage points/km for downhill cells and [0,30] for other cells. This post-fit clipping is an implementation safeguard, not an exact constrained-regression solution.'),
      mathpara(base,['r̂ = ',sup('(DᵀD + λI)','−1'),'(Dᵀy + λ',sub('r','0'),')']),
      para('Only training observations enter the design matrix and prior. The regularization candidates are 0.1, 1, 10, and 100; selection uses validation-set vehicle-macro MAE, with a simpler conceptual model preferred when its error is within 1% of the best. Road direction is a local categorical index, not a transferable physical law. The method estimates shared operating-condition intensities; task totals alone do not uniquely identify the true consumption of each individual slice.'),
      para('For a slice of length d kilometers, its signed net estimate is r times d. Published conservative queries instead use max(r,0) times d. Route queries sum these slice demands and the corresponding length-integrated travel times. Travel-time coefficients are fitted separately from training-task moving time after subtracting observed low-speed dwell, using ridge strength 10 and coefficient bounds corresponding to 3–45 km/h. Service queues remain part of the operational simulator, not the moving-time label. Additional truck classes retain explicitly configured scaling rather than being counted as independently validated vehicle types.'),
      para('Chronological holdout validation and publication of query parameters',heading),
      para('The 30 complete dates are divided chronologically into 18 training, 6 validation, and 6 test dates. The corresponding eligible task counts are 6,802, 2,066, and 1,500. All intervals and slices of a task remain in the same partition; test outcomes do not enter fitting or model selection. At the 30-m calculation scale, validation selects joint shrinkage with λ=100. On the 1,500 held-out tasks, the task-type mean, condition-pooled statistics, and joint model have vehicle-macro MAEs of 1.547, 1.414, and 0.797 SOC percentage points, respectively; their macro RMSEs are 1.983, 1.895, and 1.188. The joint model reduces macro MAE by 48.49% relative to the task-type mean under this protocol.'),
      para('These energy errors evaluate signed task-level net prediction. After negative cell intensities are truncated for conservative dispatch, the macro MAE is 1.201 SOC percentage points; the 0.797 result must not be assigned to that different query definition. Moving-time macro MAE is 1.263 min on the same test tasks. Vehicle leave-out checks use map-only grade support and yield macro MAEs ranging from 0.864 to 1.292 SOC percentage points. Route-family leave-out errors range from 0.447 to 2.503, showing that applicability depends on operating-condition coverage. These are aggregate-task validation results, not measured 30-m energy accuracy.'),
      para('Every published query retains its model version, condition class, parameter source, and support information. On an extended road map, parameters are transferred as per-kilometer intensities and integrated over the new lengths; direction alignment and grade compatibility are checked, and unmatched roads use explicitly labeled condition-based extrapolation. This transfer does not inherit historical test accuracy as a field-validation claim for new roads. The dispatch results in the present manuscript remain tied to their originally frozen reference table. The updated calibration and its held-out validation establish the revised input-model method; replacing the table does not retrospectively change those archived scheduling outcomes.')]
    anchor=ps[113];idx=body.index(anchor)
    for p in additions:body.insert(idx,p);idx+=1
    parts['word/document.xml']=E.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
    with ZipFile(TARGET,'w',ZIP_DEFLATED) as z:
        for n,b in parts.items():z.writestr(n,b)
    assert SOURCE.read_bytes()==original
    with ZipFile(SOURCE) as s,ZipFile(TARGET) as t:
        changed=[n for n in s.namelist() if s.read(n)!=t.read(n)]
        assert changed==['word/document.xml'],changed
        a=E.fromstring(s.read('word/document.xml'));b=E.fromstring(t.read('word/document.xml'))
        # All non-energy sections, opaque OLE equations, fields, relationships,
        # figures, styles and tables remain unchanged.
        assert len(a.xpath('//w:object',namespaces=ns))==len(b.xpath('//w:object',namespaces=ns))
        old=a.find(w('body'));new=b.find(w('body'))
        old_tail=old[old.index(a.findall('w:body/w:p',ns)[113]):]
        new_p=b.findall('w:body/w:p',ns)
        new_anchor=next(p for p in new_p if ''.join(p.xpath('.//w:t/text()',namespaces=ns))=='Dispatching Problem Formulation')
        new_tail=new[new.index(new_anchor):]
        assert [E.tostring(x) for x in old_tail]==[E.tostring(x) for x in new_tail]
    evidence=dict(original=str(SOURCE),output=str(TARGET),source_sha256=sha(original),output_sha256=sha(TARGET.read_bytes()),
       changed_parts=changed,baseline_experiments_modified=False,net_macro_mae=.7970534173064656,
       conservative_dispatch_macro_mae=1.200518549958081,all_other_package_parts_preserved=True)
    (W/'paper_edit_verification.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(evidence,ensure_ascii=False))

if __name__=='__main__':main()
