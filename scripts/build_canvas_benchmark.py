"""Build the five-case canvas pilot from curated, generated source images.

Source scenes are original synthetic images, not extracted paper examples.
Re-running preserves the sources and deterministically rebuilds annotation assets.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil

from src.data.canvas import CanvasInstruction, render_canvas

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'assets/GenBench/canvas_multi_object_v1'
GENERATED = Path('/home/yankai/.codex/generated_images/01a19f44-f182-7d21-8bd2-04887dfcd2d3')
BENCHMARK_INSTRUCTION = {
    'zh': '遵从第二幅图的画布指令进行编辑',
    'en': 'Edit the image following the canvas instructions in the second image.',
}


def shape(kind, points, color='#ef4444', text='', font_size=.029):
    return dict(type=kind, points=points, color=color, width=.005, text=text, font_size=font_size)


def ellipse(box, color='#ef4444'):
    return shape('ellipse', [[box[0], box[1]], [box[2], box[3]]], color)


def arrow(start, end, color='#ef4444'):
    return shape('arrow', [start, end], color)


def note(point, text, color='#ef4444', font_size=.029):
    return shape('text', [point], color, text, font_size)


CASES = [
 dict(id='01-cat-dog-swap', file='exec-de38a2ba-5d4c-475d-ad7e-43285b248c25.png',
      title='猫狗交换位置', difficulty='双对象源目标交叉',
      zh='将圈出的橘猫和黑白狗交换位置。橘猫移到狗原来的位置，黑白狗移到猫原来的位置，保持各自身份、外观和自然坐姿。场景中仍然只有一只猫和一只狗，保留庭院和长椅，重新生成合理的接触阴影。',
      en='Swap the circled ginger cat and black-and-white dog. Move each to the other’s original position, preserving identity, appearance and natural sitting poses. Keep exactly one cat and one dog, preserve the patio and bench, and update contact shadows naturally.',
      annotations=[ellipse([.065,.36,.33,.80]),ellipse([.63,.28,.94,.80],'#2563eb'),arrow([.31,.42],[.71,.42]),arrow([.66,.73],[.29,.73],'#2563eb'),note([.35,.28],'Swap positions')],
      objects=[{'id':'cat','name':'ginger cat','source_box':[.065,.36,.33,.80],'target_anchor':[.755,.78]}, {'id':'dog','name':'black-and-white dog','source_box':[.63,.28,.94,.80],'target_anchor':[.25,.78]}],
      criteria=['猫在原狗位置、狗在原猫位置，两个方向均完成','猫狗身份及各自毛色保留，数量各一，无融合或重复','原区域自然修复，坐姿和地面接触合理','庭院、长椅及无关对象保持，指令标记完全移除']),
 dict(id='02-three-cup-cycle', file='exec-fa89d048-f56f-4e17-b2cc-4588e3a349fd.png',
      title='三只杯子循环换位', difficulty='三个对象形成循环依赖',
      zh='按照同色箭头让三只杯子循环换位：红杯移到蓝杯原位，蓝杯移到黄杯原位，黄杯移到红杯原位。最终从左到右是黄、红、蓝。移动整只杯子，保留每只杯子的形状、釉面和把手，禁止仅给原地杯子改色。保持杯子数量为三，背景和台面不变。',
      en='Move the three entire mugs in a cycle following the matching colored arrows: red to the original blue position, blue to the original yellow position, yellow to the original red position. Final left-to-right order: yellow, red, blue. Preserve each mug’s shape, glaze and handle; do not merely recolor stationary mugs. Keep exactly three mugs and preserve the kitchen and countertop.',
      annotations=[ellipse([.151,.525,.339,.775]),ellipse([.424,.525,.61,.775],'#2563eb'),ellipse([.698,.525,.884,.775],'#d97706'),arrow([.247,.53],[.505,.53]),arrow([.52,.50],[.785,.50],'#2563eb'),arrow([.785,.43],[.245,.43],'#d97706'),note([.25,.31],'Move mugs: red → blue → yellow → red',font_size=.027)],
      objects=[{'id':'red','name':'red mug','source_box':[.151,.525,.339,.775],'target_anchor':[.51,.65]}, {'id':'blue','name':'blue mug','source_box':[.424,.525,.61,.775],'target_anchor':[.78,.65]}, {'id':'yellow','name':'yellow mug','source_box':[.698,.525,.884,.775],'target_anchor':[.24,.65]}],
      criteria=['最终从左到右为黄、红、蓝，三个移动要求共同完成','白色底带跟随红杯、金色星星和杯口跟随蓝杯、白色花朵跟随黄杯移动，不能仅改色','杯子在台面上有合理的接触和阴影，数量为三','厨房及台面保持，圈线与文字不出现在结果中']),
 dict(id='03-robot-table-duck', file='exec-5c16945e-e70e-41f6-a447-7cc198520979.png',
      title='机器人放下桌子并拿鸭子', difficulty='隐式关联姿态变化与目标遮挡',
      zh='将圈出的木桌放到右前方箭头所指的地面区域，四条桌腿自然落地，机器人松开桌子。将圈出的黄色玩具鸭移到左上方小圈位置，由机器人自身的右手（画面左侧的手）拿着。允许机器人为此调整右臂、右手及必要的另一只手姿态，保持手臂与身体连接。桌子、鸭子各保留一个，其他实验室内容保持。',
      en='Set the circled wooden table down on the front-right floor indicated by its arrow, with all four table legs supported, and have the robot release it. Move the yellow toy duck to the small upper-left destination circle, held by the robot’s own right hand (the hand on the viewer’s left). Adjust the necessary arm and hand poses while keeping them connected to the body. Retain one table and one duck and preserve unrelated laboratory content.',
      annotations=[shape('polygon',[[.20,.37],[.67,.35],[.67,.73],[.20,.75]]),arrow([.65,.48],[.73,.86]),ellipse([.61,.78,.85,.94]),ellipse([.75,.75,.83,.86],'#2563eb'),arrow([.75,.76],[.28,.30],'#2563eb'),ellipse([.23,.24,.32,.35],'#2563eb'),note([.65,.55],'Table → floor'),note([.12,.17],'Duck → robot’s RIGHT hand','#2563eb',.027)],
      objects=[{'id':'table','name':'wooden table','source_box':[.21,.35,.665,.735],'target_anchor':[.73,.86]}, {'id':'duck','name':'yellow toy duck','source_box':[.75,.75,.83,.86],'target_anchor':[.275,.30]}],
      criteria=['桌子在右前方地面自然放稳，机器人已松开桌子','鸭子离开原地并被机器人自身右手拿在指定位置','机器人的肩肘腕和抓握随指令合理变化，四肢保持连接','允许必要的关联变化；桌子、鸭子各一个，无关实验室内容保留']),
 dict(id='04-articulated-arm-cube', file='exec-349ab80f-50ef-4c4c-8031-f023563c65d4.png',
      title='抬起局部手臂并托住方块', difficulty='局部对象语义移动与接触',
      zh='将圈出的机器人左前臂和手（画面右侧）抬到上方红箭头所指的小圈，手掌向上。通过肩、肘和腕的合理转动完成动作，保持手臂与身体连接。把台座上的红色方块沿蓝箭头移到抬起的手掌上，让手掌自然托住方块。台座留空，身体和另一条手臂尽量保持。',
      en='Raise the circled left forearm and hand of the robot (on the viewer’s right) to the small upper destination circle indicated by the red arrow, palm up. Articulate the shoulder, elbow and wrist naturally and keep the arm connected to the body. Move the red cube from its pedestal along the blue arrow onto the raised palm, with plausible support and contact. Leave the pedestal empty and preserve the rest of the robot where possible.',
      annotations=[shape('polygon',[[.47,.32],[.53,.34],[.70,.47],[.70,.55],[.61,.55],[.48,.40]]),arrow([.64,.47],[.68,.30]),ellipse([.63,.24,.75,.36]),ellipse([.79,.62,.87,.73],'#2563eb'),arrow([.83,.62],[.70,.275],'#2563eb'),note([.52,.15],'Raise arm; keep joints connected',font_size=.027),note([.76,.46],'Cube → palm','#2563eb',.027)],
      objects=[{'id':'forearm','name':'robot left forearm and hand','source_box':[.47,.32,.70,.55],'target_anchor':[.69,.30]}, {'id':'cube','name':'red cube','source_box':[.79,.62,.87,.73],'target_anchor':[.70,.275]}],
      criteria=['指定局部手臂抬到目标区域，通过关节转动完成而非断肢平移','红方块从台座移到抬起的手掌上，接触与支撑成立','机器人身份及整体结构保留，无多余手臂、手或方块','原台座自然留空，无关墙面、地面保持，去除全部指令标记']),
 dict(id='05-plant-ottoman-occlusion', file='exec-bcbc4480-d31c-4a1f-85a0-ce3b69f7c7f9.png',
      title='绿植与脚凳换位并修复遮挡', difficulty='不同轮廓交换与被遮挡背景补全',
      zh='把圈出的整盆龟背竹（含陶盆）与蓝绿色脚凳交换位置：绿植放到原脚凳的右侧位置，脚凳移到原花盆的左侧位置。保持两者各自的大小、材质和外观，均落在地面。根据新位置更新对沙发的遮挡、地面接触和阴影，并自然补全原先被叶片及花盆遮挡的沙发与地面。保留右侧边桌和书。',
      en='Swap the circled entire monstera plant, including its terracotta pot, with the teal ottoman. Place the plant at the ottoman’s original right-side position and the ottoman at the pot’s original left-side position. Preserve their respective sizes, materials and identities, with both supported on the floor. Update sofa occlusion, contact and shadows, and reconstruct the sofa and floor previously hidden by the plant. Preserve the right side table and book.',
      annotations=[shape('polygon',[[.025,.30],[.15,.20],[.30,.20],[.395,.38],[.395,.67],[.30,.91],[.13,.92],[.13,.69],[.025,.67]]),ellipse([.62,.61,.86,.94],'#2563eb'),arrow([.34,.29],[.72,.29]),arrow([.65,.82],[.29,.82],'#2563eb'),note([.41,.17],'Swap plant and ottoman',font_size=.03)],
      objects=[{'id':'plant','name':'monstera and terracotta pot','source_box':[.025,.20,.395,.92],'target_anchor':[.74,.88]}, {'id':'ottoman','name':'teal ottoman','source_box':[.62,.61,.86,.94],'target_anchor':[.205,.87]}],
      criteria=['整盆绿植到右侧、脚凳到左侧，两项均完成且各一个','绿植含叶片和陶盆完整移动，材质和物体尺度合理','修复原绿植后方的沙发和地面，新位置遮挡和光照成立','右侧边桌、书以及无关室内布局保持，去除标注']),
]


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    records = []
    for case in CASES:
        directory = DEST / case['id']; directory.mkdir(exist_ok=True)
        source = directory / 'source.png'
        if not source.exists():
            shutil.copyfile(GENERATED / case['file'], source)
        from PIL import Image
        with Image.open(source) as im:
            width, height = im.size
        instruction = CanvasInstruction(width=width, height=height, annotations=case['annotations'])
        annotated, layer = render_canvas(source, instruction)
        annotated.save(directory / 'annotated.png')
        layer.save(directory / 'instruction-layer.png')
        for name in ('source', 'annotated'):
            with Image.open(directory / (name + '.png')) as opened:
                preview = opened.convert('RGB'); preview.thumbnail((640, 426))
                preview.save(directory / (name + '-preview.webp'), quality=88)
        (directory / 'canvas.json').write_text(instruction.model_dump_json(indent=2) + '\n', encoding='utf-8')
        provenance = dict(origin='original_synthetic_source', generator='built-in image_gen',
                          created_date='2026-11-03', paper_images=False,
                          inspiration='VibeEdit canvas interface and project multi-object task definition',
                          source_sha256=hashlib.sha256(source.read_bytes()).hexdigest())
        record = dict(id=case['id'], task_type='CanvasEdit', prompt=BENCHMARK_INSTRUCTION,
                      input_images=[f"{case['id']}/source.png", f"{case['id']}/annotated.png"],
                      seed=42, width=width, height=height, num_inference_steps=28,
                      evaluation_focus=case['criteria'], source=provenance,
                      extra=dict(title=case['title'], difficulty=case['difficulty'],
                                 canvas_input_mode='canvas_instruction',
                                 evaluation_instruction={'zh':case['zh'], 'en':case['en']},
                                 canvas=instruction.model_dump(mode='json'),
                                 canvas_protocol='source-and-annotated-v1', objects=case['objects'],
                                 limitations=case.get('limitation',''),
                                 has_ground_truth=False))
        records.append(record)
    (DEST / 'manifest.json').write_text(json.dumps({'version':1, 'samples':records},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Built {len(records)} cases in {DEST}')

if __name__ == '__main__':
    main()
