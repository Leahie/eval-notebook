# briefs_dataset.json: where it comes from and why

**Chosen:** Pitt Image Ads + Atypicality annotations (`aty.csv`, 14,208 rows), as redistributed in
github.com/mseslami/creative-idea-generation (MIT). Upstream: Hussain et al. CVPR 2017 (ads + action-reason QA),
Guo et al. ICCV 2021 (atypicality types).

**Why:** It's the only downloadable set with an explicit *Object Replacement* label that
matches Phillips & McQuarrie's replacement: "the object placed in the context of another object" (shown) and
"the object which is replaced (expected object)" (absent). Each ad also has an action-reason line
("I should X because Y"), which becomes the brief. These are real ads, so every pair is a replacement that people actually made and readers understood.
Pool: 793 images with Object Replacement, 197 with 2+ annotators agreeing. I hand-picked 44 with clear, single-direction pairs
(I skipped sexual, IP-character, and ambiguous ones), paraphrased the brief, and removed brand names.

**Fields:** B-series schema (`id`, `brief`, `domain`, `difficulty`) plus `metaphor_type`, `reference.shown/absent/message`
(ground truth, which a grader can use as a "human answer" for the pair; never show it to the composer), `provenance.image_id/agreement`, `license`.
`tasks_dataset30.json` = D01 (test) + 29 from a seed-7 shuffle, in the same shape as tasks_replacement30.json.

**License caveat:** The Pitt ads page gives no explicit license (it's an academic release for research). We use only short concept text, with no images, and the briefs are paraphrased.

**Rejected:**
- VMetaphor-Bench / Blending Concepts (2609.02502) has the best labels (replacement/fusion/juxtaposition, CC-BY-4.0), but no data URL is published.
- MetaCLUE is not released.
- HAIVMet (Zenodo, CC-BY-4.0) is linguistic metaphors with no P&M type and 9.7 GB of image zips.
- VisualPun-Bench is NC with no type labels.
- MetaphorVU is video.
