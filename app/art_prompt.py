"""Translate familiar teaching subjects locally, reject unrecognized Chinese."""
import re

SUBJECTS = {
    "牛顿":"Sir Isaac Newton, a young English scientist with shoulder-length wavy brown hair wearing a dark 17th century coat and white cravat",
    "爱因斯坦":"Albert Einstein, wild white hair, dark suit",
    "伽利略":"Galileo Galilei, bearded Italian astronomer wearing Renaissance robes",
    "居里夫人":"Marie Curie in her laboratory coat",
    "小男孩":"a young boy", "小女孩":"a young girl", "老师":"a teacher", "学生":"a student",
}
PLACES = {
    "苹果树下":"beneath a large apple tree with bright red apples hanging from leafy branches overhead in an English orchard",
    "树下":"under a leafy tree", "教室里":"in a classroom", "黑板前":"in front of a chalkboard",
    "实验室里":"in a science laboratory", "草地上":"on a grassy meadow", "花园里":"in a garden",
}
POSES = {"站":"standing upright", "坐":"sitting", "躺":"lying", "走":"walking"}
OBJECTS = {"苹果树":"an apple tree with ripe red apples", "地球":"planet Earth seen from space",
           "月球":"the Moon", "太阳系":"the solar system", "星空":"the night sky", "宇宙":"outer space",
           "火星":"planet Mars", "银河系":"the Milky Way galaxy"}


def local_prompt(text):
    text=text.strip()
    if not re.search(r"[一-鿿]",text):
        return text
    core=re.sub(r"^(请)?(帮我)?(画|绘制|生成)(一[张幅])?", "",text).rstrip("。！")
    if core in OBJECTS:
        return OBJECTS[core]+", detailed science illustration, natural colors, no lettering"
    m=re.fullmatch(r"(.+?)(站|坐|躺|走)(?:着)?在(.+)", core)
    if m and m[1] in SUBJECTS and m[3] in PLACES:
        if m[1]=="牛顿" and m[3]=="苹果树下":
            return (f"Full length view of a solitary Isaac Newton {POSES[m[2]].split()[0]} under an old apple tree, "
                    "a few red apples hanging overhead, looking up in thought, long curly hair, "
                    "dark 17th century coat and white collar, grassy English orchard, soft golden sunlight, cinematic film still")
        return (f"{SUBJECTS[m[1]]}, {POSES[m[2]]} {PLACES[m[3]]}, "
                "medium wide shot, single person prominent in the foreground, warm afternoon sunlight, "
                "beautiful detailed historical oil painting, no lettering")
    raise ValueError("本地词库无法完整理解这句描述。请填入英文绘图词，或选择在线翻译。")
