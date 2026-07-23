# Reference verification notes for the Layer12 journal paper

## Verification basis

This list was checked on 24 July 2026 against four types of evidence:

1. The titles and abstracts exported in `paper/题目及摘要.txt` and the binary EndNote library present in the repository.
2. The first pages, metadata, abstracts, and bibliographies of the PDFs under `paper/`, including the review article, the autonomous-truck papers, Mining-Gym, and the stochastic short-term planning paper.
3. Crossref records and primary publisher pages (Elsevier, Springer Nature, Taylor & Francis, Wiley, INFORMS, MDPI, Frontiers, and IEEE) for authors, venue, volume, issue, pages/article number, and DOI.
4. The structure of `D:\\论文电动汽车电池管理\\论文电动汽车电池管理\\generate_paper\\小论文723.docx`. Only its section rhythm was inspected. No wording was reused.

The machine-readable companion is `paper/final/references.json`. Its first eleven records deliberately follow the citation order required by the current introduction. DOI strings are canonical identifiers without URL prefixes.

## Recommended citation order and narrative role

### Core introduction sequence ([1]-[11])

1. **Ali Moradi Afrapoli and Hooman Askari-Nasab.** "Mining fleet management systems: a review of models and algorithms." *International Journal of Mining, Reclamation and Environment* 33(1) (2019): 42-60. DOI: [10.1080/17480930.2017.1336607](https://doi.org/10.1080/17480930.2017.1336607).
   **Use for:** the standard decomposition of fleet management into routing, production/flow allocation, and real-time dispatching; limitations of academic and industrial systems. The DOI year reflects online publication (2017), while the issue year is 2019.

2. **Amanda Smith, Jeff Linderoth, and James Luedtke.** "Optimization-based dispatching policies for open-pit mining." *Optimization and Engineering* 22(3) (2021): 1347-1387. DOI: [10.1007/s11081-021-09628-w](https://doi.org/10.1007/s11081-021-09628-w).
   **Use for:** queue-aware flow targets, time-indexed MIP dispatch, and the online detail-versus-solve-time trade-off.

3. **Mehrnaz Mohtasham, Hossein Mirzaei-Nasirabad, Hooman Askari-Nasab, and Behrooz Alizadeh.** "Multi-stage optimization framework for the real-time truck decision problem in open-pit mines: a case study on Sungun copper mine." *International Journal of Mining, Reclamation and Environment* 36(7) (2022): 461-491. DOI: [10.1080/17480930.2022.2067709](https://doi.org/10.1080/17480930.2022.2067709).
   **Use for:** fleet sizing, allocation, and real-time dispatch as sequential planning levels; discrete-event evaluation against DISPATCH-style rules.

4. **Ali Moradi Afrapoli, Mohammad Tabesh, and Hooman Askari-Nasab.** "A multiple objective transportation problem approach to dynamic truck dispatching in surface mines." *European Journal of Operational Research* 276(1) (2019): 331-342. DOI: [10.1016/j.ejor.2019.01.008](https://doi.org/10.1016/j.ejor.2019.01.008).
   **Use for:** joint treatment of shovel idle time, truck waiting, and production-plan deviation; the transportation-model ancestry of centralized assignment.

5. **Xiaotong Zhang, Ao Guo, Yunfeng Ai, Bin Tian, and Long Chen.** "Real-Time Scheduling of Autonomous Mining Trucks via Flow Allocation-Accelerated Tabu Search." *IEEE Transactions on Intelligent Vehicles* 7(3) (2022): 466-479. DOI: [10.1109/TIV.2022.3166564](https://doi.org/10.1109/TIV.2022.3166564).
   **Use for:** autonomous-truck trip and speed coordination, with flow allocation guiding real-time search.

6. **Zhichao Wang, Jue Yang, Yanbiao Feng, Yiting Kang, and Yong Li.** "A Two-Stage Energy-Efficiency Optimization Approach for Conflict-Free Dispatching in Open-Pit Mines." *IET Intelligent Transport Systems* 19(1) (2025): e70003. DOI: [10.1049/itr2.70003](https://doi.org/10.1049/itr2.70003).
   **Use for:** energy-efficient speed trajectories and conflict-free fleet scheduling. This local PDF provides a direct primary-source check.

7. **Li Zhang, Wenxuan Shan, Bin Zhou, and Bin Yu.** "A dynamic dispatching problem for autonomous mine trucks in open-pit mines considering endogenous congestion." *Transportation Research Part C: Emerging Technologies* 150 (2023): 104080. DOI: [10.1016/j.trc.2023.104080](https://doi.org/10.1016/j.trc.2023.104080).
   **Use for:** rolling-horizon, time-space-network dispatch with intersection road resources. Cite this formal journal DOI, not the earlier SSRN DOI `10.2139/ssrn.4264718`.

8. **Da Huo, Yuksel Asli Sari, Ryan Kealey, and Qian Zhang.** "Reinforcement Learning-Based Fleet Dispatching for Greenhouse Gas Emission Reduction in Open-Pit Mining Operations." *Resources, Conservation and Recycling* 188 (2023): 106664. DOI: [10.1016/j.resconrec.2022.106664](https://doi.org/10.1016/j.resconrec.2022.106664).
   **Use for:** model-free Q-learning for production-preserving emissions reduction under traffic, queueing, and maintenance states.

9. **Roberto Noriega, Yashar Pourrahimian, and Hooman Askari-Nasab.** "Deep Reinforcement Learning based real-time open-pit mining truck dispatching system." *Computers & Operations Research* 173 (2025): 106815. DOI: [10.1016/j.cor.2024.106815](https://doi.org/10.1016/j.cor.2024.106815).
   **Use for:** DDQN/DRL dispatch trained in a discrete-event mine environment under equipment uncertainty.

10. **João Pedro de Carvalho and Roussos Dimitrakopoulos.** "Integrating Production Planning with Truck-Dispatching Decisions through Reinforcement Learning While Managing Uncertainty." *Minerals* 11(6) (2021): 587. DOI: [10.3390/min11060587](https://doi.org/10.3390/min11060587).
    **Use for:** linking RL dispatch decisions to a fixed production sequence under operational and geological uncertainty.

11. **Akhil Bhimaraju, S. Rasoul Etesami, and Lav R. Varshney.** "Dynamic batching of online arrivals to leverage economies of scale." *European Journal of Operational Research* 328(3) (2026): 749-761. DOI: [10.1016/j.ejor.2025.07.044](https://doi.org/10.1016/j.ejor.2025.07.044).
    **Use for:** the general online-arrival trade-off between waiting cost and the economies of combining requests. This is the formal journal version of the earlier work circulated as "Dynamic Batching of Online Arrivals."

### Optimization, uncertainty, and shift feasibility ([12]-[19])

12. **Google OR-Tools Team.** "Assignment as a Minimum Cost Flow Problem." *Google for Developers: OR-Tools Optimization Guide*. Accessed 24 July 2026. https://developers.google.com/optimization/flow/assignment_min_cost_flow.
    **Use for:** the established minimum-cost-flow algorithmic foundation. Do not imply that Layer12 contributes a new flow algorithm.

13. **Stéphane Alarie and Michel Gamache.** "Overview of Solution Strategies Used in Truck Dispatching Systems for Open Pit Mines." *International Journal of Surface Mining, Reclamation and Environment* 16(1) (2002): 59-76. DOI: [10.1076/ijsm.16.1.59.3408](https://doi.org/10.1076/ijsm.16.1.59.3408).
    **Use for:** historical single-stage versus multi-stage dispatch architecture and operational rules.

14. **Mohan Munirathinam and Jon C. Yingling.** "A review of computer-based truck dispatching strategies for surface mining operations." *International Journal of Surface Mining, Reclamation and Environment* 8(1) (1994): 1-15. DOI: [10.1080/09208119408964750](https://doi.org/10.1080/09208119408964750).
    **Use for:** early computer-based dispatch context; cite sparingly because [1] and [13] already cover the broader history.

15. **Hossein Mirzaei-Nasirabad, Mehrnaz Mohtasham, Hooman Askari-Nasab, and Behrooz Alizadeh.** "An optimization model for the real-time truck dispatching problem in open-pit mining operations." *Optimization and Engineering* 24(4) (2023): 2449-2473. DOI: [10.1007/s11081-022-09780-x](https://doi.org/10.1007/s11081-022-09780-x).
    **Use for:** multi-objective dynamic allocation and comparison with shovel-idle, ratio-variance, and plan-deviation heuristics.

16. **Ezzeddin Bakhtavar and Hassan Mahmoudi.** "Development of a scenario-based robust model for the optimal truck-shovel allocation in open-pit mining." *Computers & Operations Research* 115 (2020): 104539. DOI: [10.1016/j.cor.2018.08.003](https://doi.org/10.1016/j.cor.2018.08.003).
    **Use for:** robust allocation under shovel-output, crusher-capacity, and truck-availability uncertainty.

17. **Christian Both and Roussos Dimitrakopoulos.** "Joint stochastic short-term production scheduling and fleet management optimization for mining complexes." *Optimization and Engineering* 21(4) (2020): 1717-1743. DOI: [10.1007/s11081-020-09495-x](https://doi.org/10.1007/s11081-020-09495-x).
    **Use for:** joint extraction sequencing, shovel relocation, heterogeneous fleet scheduling, and downstream allocation. A local PDF confirms the complete metadata.

18. **Mohammadreza Chamanbaz, Konstantin M. Seiler, and Stefan Trpkovski.** "Stochastic haul rate planning using two-stage stochastic programming and model predictive control." *Optimization and Engineering* (online 2025). DOI: [10.1007/s11081-025-10002-3](https://doi.org/10.1007/s11081-025-10002-3).
    **Use for:** receding-horizon haul-rate planning under failures and continuous operational variations. Keep as online-first until volume and pagination are assigned.

19. **Guilherme S. Bastos.** "Decision Making applied to Shift Change in Stochastic Open-pit Mining Truck Dispatching." *IFAC Proceedings Volumes* 46(16) (2013): 34-39. DOI: [10.3182/20130825-4-US-2038.00090](https://doi.org/10.3182/20130825-4-US-2038.00090).
    **Use for:** stochastic shift-change feasibility and overtime risk. It supports the motivation for an explicit end-of-shift return check, not the specific Layer12 constraint design.

### Low-carbon dispatch, RL, and reproducible simulation ([20]-[26])

20. **Qian Wang, Qinghua Gu, Xuexian Li, and Naixue Xiong.** "Comprehensive overview: Fleet management drives green and climate-smart open pit mine." *Renewable and Sustainable Energy Reviews* 189 (2024): 113942. DOI: [10.1016/j.rser.2023.113942](https://doi.org/10.1016/j.rser.2023.113942).
    **Use for:** careful claims about haulage cost, energy, emissions, and the transition toward green fleet management. The local PDF is the preferred evidence source for any numerical background claim.

21. **Da Huo, Yuksel Asli Sari, and Qian Zhang.** "Smart dispatching for low-carbon mining fleet: A deep reinforcement learning approach." *Journal of Cleaner Production* 435 (2024): 140459. DOI: [10.1016/j.jclepro.2023.140459](https://doi.org/10.1016/j.jclepro.2023.140459).
    **Use for:** DDQN-based adaptation to disruptions and low-carbon fleet objectives.

22. **Mohammadreza Kazemi Ashtiani, Ali Moradi Afrapoli, John Doucette, and Hooman Askari-Nasab.** "A Stochastic Energy-Efficient Robust Simulation-Based Truck Dispatching Optimization for Simultaneous GHG Mitigation and Operational Excellence in Open-Pit Mines." *Simulation Modelling Practice and Theory* 138 (2025): 103026. DOI: [10.1016/j.simpat.2024.103026](https://doi.org/10.1016/j.simpat.2024.103026).
    **Use for:** simulation-based joint evaluation of production adherence, equipment waiting, and fuel-related emissions.

23. **Yao Huang, Yinan Guo, Guoyu Chen, Hong Wei, Xiaoxiao Zhao, Shengxiang Yang, and Shirong Ge.** "Q-learning assisted multi-objective evolutionary optimization for low-carbon scheduling of open-pit mine trucks." *Swarm and Evolutionary Computation* 92 (2025): 101778. DOI: [10.1016/j.swevo.2024.101778](https://doi.org/10.1016/j.swevo.2024.101778).
    **Use for:** road-, payload-, and operating-state-dependent emissions in bi-objective mine scheduling.

24. **Kaiqi Zhao, Zhengke Liu, Wenzhuo Du, Huabo Lu, Bin Zhou, Guizhen Yu, and Xiaolei Ma.** "Hierarchical multiagent reinforcement learning for sustainable truck dispatching in open-pit mining." *Transportmetrica A: Transport Science* (online 2025): 1-24. DOI: [10.1080/23249935.2025.2522360](https://doi.org/10.1080/23249935.2025.2522360).
    **Use for:** hierarchical dispatch/routing coordination under FIFO intersections and disruptions. Keep its online-first status until issue metadata stabilize.

25. **Naser Badakhshan, Ezzeddin Bakhtavar, Kourosh Shahriar, Hassan Khosravi, Sajjad Afraei, and Eugene Ben-Awuah.** "Unmanned mining fleet Management: A Multi-Objective framework integrating deep reinforcement learning and Internet of Things." *Expert Systems with Applications* 287 (2025): 128238. DOI: [10.1016/j.eswa.2025.128238](https://doi.org/10.1016/j.eswa.2025.128238).
    **Use for:** current IoT/DRL fleet-management context. The local PDF confirms metadata; avoid borrowing its broad claims without checking the underlying experiment.

26. **Chayan Banerjee, Kien Nguyen, and Clinton Fookes.** "Mining-Gym: A Configurable RL Benchmarking Environment for Truck Dispatch Scheduling." *arXiv* (2025): arXiv:2503.19195. DOI: [10.48550/arXiv.2503.19195](https://doi.org/10.48550/arXiv.2503.19195).
    **Use for:** reproducible discrete-event/RL benchmarking and failure scenarios. Label it explicitly as a preprint; it should not be presented as peer-reviewed evidence for performance superiority.

### Battery-electric haulage, swapping, and energy provenance ([27]-[30])

27. **Yufeng Xiao, Wei Zhou, Boyu Luan, Keyi Yang, and Yuqing Yang.** "Truck Transportation Scheduling for a New Transport Mode of Battery-Swapping Trucks in Open-Pit Mines." *Applied Sciences* 14(22) (2024): 10185. DOI: [10.3390/app142210185](https://doi.org/10.3390/app142210185).
    **Use for:** mine-specific integration of haul cycles, battery swapping stations, and battery inventory.

28. **Chaoli Mao, Yonghong Tan, Shuangbo Xie, XueBin Zhou, Xianren Zeng, and Linhui Wang.** "A hierarchical optimization model for off-peak battery swapping scheduling of electric trucks in open-pit mines." *Frontiers in Computer Science* 7 (2025): 1729185. DOI: [10.3389/fcomp.2025.1729185](https://doi.org/10.3389/fcomp.2025.1729185).
    **Use for:** synchronized swapping demand, station queue bottlenecks, and proactive/off-peak clearing. It is close to the Layer12 application domain but does not replace the paper's full-chain SOC-feasibility argument.

29. **Haichao Huang, Hongdi He, Yizhou Wang, Zhe Zhang, and Tonggen Wang.** "Energy consumption prediction of electric vehicles for data-scarce scenarios using pre-trained model." *Transportation Research Part D: Transport and Environment* 146 (2025): 104830. DOI: [10.1016/j.trd.2025.104830](https://doi.org/10.1016/j.trd.2025.104830).
    **Use for:** the general motivation for provenance-aware energy prediction when direct data are sparse. The local PDF verifies metadata. Do not claim that its transformer model is used in the mine simulator.

30. **Frank Yifan Wang, Zhuoxu Chen, and Zechun Hu.** "Comprehensive optimization of electrical heavy-duty truck battery swap stations with a SOC-dependent charge scheduling method." *Energy* 308 (2024): 132773. DOI: [10.1016/j.energy.2024.132773](https://doi.org/10.1016/j.energy.2024.132773).
    **Use for:** SOC-dependent battery inventory and charge scheduling at heavy-duty truck swapping stations; useful background for explicit battery-resource reservations.

## Suggested placement in the manuscript

- **Introduction, fleet-management lineage:** [1]-[4], followed by [13]-[15] only where historical detail is needed. Avoid listing all classical studies in separate sentences.
- **Optimization and uncertainty:** [2]-[4], [12], [15]-[18]. Cite [12] for the actual OR-Tools assignment construction, not as an adaptive-clearing contribution.
- **Autonomous road interactions:** [5]-[7]. These establish why road-level state matters but do not support claims about battery swapping.
- **Low-carbon and RL context:** [8]-[10], [20]-[26]. Use this group to delimit the paper: Layer12 is optimization-based, does not train an RL policy, and enforces feasibility before assignment.
- **Adaptive clearing mechanism:** [11] provides the closest general batching theory. The manuscript should describe Layer12's SOC urgency, facility pressure, and end-of-shift contraction as mine-specific extensions rather than claiming that online batching itself is new.
- **Battery-electric and swapping constraints:** [27]-[30]. Use [27], [28], and [30] for station/battery resource coupling; use [29] only for data-scarcity and provenance motivation.
- **End-of-shift feasibility:** [19], with cautious wording: it motivates the operational issue but does not establish the exact return-to-parking rule implemented here.

## Items not recommended for the final bibliography

- The SSRN version of Zhang et al.'s endogenous-congestion paper (`10.2139/ssrn.4264718`): superseded by [7].
- Placeholder citations such as "Zhang et al., rolling-horizon truck dispatching" without complete authors and DOI: replace with [7].
- Repository URLs for OpenMines or Mining-Gym as substitutes for scholarly metadata. If code is discussed, cite the versioned repository separately in Data/Code Availability; use [26] for the scholarly preprint.
- 2026 intersection papers in the exported title/abstract file whose issue metadata are still changing. They are not needed to establish the current gap and may be added only after final publisher metadata are rechecked at submission.
- References from `小论文723.docx` that concern battery SOH/RUL estimation. They are outside the Layer12 paper's dispatching, energy-query, and battery-swapping scope.

## Structural observation from the reference DOCX

The reference DOCX uses a conventional Elsevier hierarchy: Introduction; a separate Related Works section; a methods section with problem formulation and progressively nested mechanism subsections; an experimental-data section; Results and Discussion with benchmark, mechanism, ablation, and case-study subsections; then Conclusions and References. Its useful structural lesson is the alternation of narrative sections with figures/tables at the point of first discussion. For the Layer12 paper, the planned seven-section structure is clearer because it integrates related work into the introduction and places data provenance before formulation. No sentence, equation, or reference ordering from that document should be copied.

## Metadata caveats for automated generation

- `pages` contains either page ranges or publisher article numbers. The DOCX builder should not prepend `pp.` when the value is an article number such as `104080`, `e70003`, or `1729185`.
- Null volume/issue/pages values indicate verified online-first records, not missing verification.
- Preserve title capitalization as stored, but the journal's final bibliography style may sentence-case titles automatically.
- DOI identifiers are case-insensitive. They are stored in publisher-facing capitalization where useful and should be rendered as `https://doi.org/<doi>`.
