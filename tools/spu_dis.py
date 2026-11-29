"""SPU instruction decoder for the hook tools: dis(pc, word) -> text (spudump.py, spumix.py)."""
import sys, re, struct
RRR = {0x8:"selb",0xB:"shufb",0xC:"mpya",0xD:"fnms",0xE:"fma",0xF:"fms"}
RI18 = {0x21:"ila",0x08:"hbra",0x09:"hbrr"}
RI16 = {0x064:"br",0x060:"bra",0x066:"brsl",0x062:"brasl",0x042:"brnz",0x040:"brz",0x046:"brhnz",0x044:"brhz",0x081:"il",0x083:"ilh",0x082:"ilhu",0x0C1:"iohl",0x065:"fsmbi",0x061:"lqa",0x067:"lqr",0x041:"stqa",0x047:"stqr"}
RI10 = {0x1C:"ai",0x1D:"ahi",0x14:"andi",0x15:"andhi",0x16:"andbi",0x04:"ori",0x05:"orhi",0x06:"orbi",0x44:"xori",0x45:"xorhi",0x46:"xorbi",0x34:"lqd",0x24:"stqd",0x7C:"ceqi",0x7D:"ceqhi",0x7E:"ceqbi",0x4C:"cgti",0x4D:"cgthi",0x4E:"cgtbi",0x5C:"clgti",0x5D:"clgthi",0x5E:"clgtbi",0x74:"mpyi",0x75:"mpyui",0x0C:"sfi",0x0D:"sfhi"}
RR = {0x1C4:"lqx",0x144:"stqx",0x0C0:"a",0x0C8:"ah",0x040:"sf",0x048:"sfh",0x0C1:"and",0x2C1:"andc",0x041:"or",0x2C9:"orc",0x241:"xor",0x0C9:"nand",0x049:"nor",0x249:"eqv",0x3C4:"mpy",0x3CC:"mpyu",0x3C5:"mpyh",0x3C7:"mpys",0x3C6:"mpyhh",0x2C4:"fa",0x2C5:"fs",0x2C6:"fm",0x3FF:"shlqbyi",0x3FC:"rotqbyi",0x3FB:"shlqbii",0x3F8:"rotqbii",0x3FD:"rotqmbyi",0x3F9:"rotqmbii",0x07B:"shli",0x07F:"shlhi",0x079:"rotmi",0x07D:"rothmi",0x07A:"rotmai",0x07E:"rotmahi",0x078:"roti",0x07C:"rothi",0x05B:"shl",0x05F:"shlh",0x059:"rotm",0x05A:"rotma",0x058:"rot",0x05C:"roth",0x240:"cgt",0x3C0:"ceq",0x2C0:"clgt",0x248:"cgth",0x3C8:"ceqh",0x2C8:"clgth",0x2C2:"fcgt",0x3C2:"fceq",0x1A8:"bi",0x1A9:"bisl",0x128:"biz",0x129:"binz",0x12A:"bihz",0x12B:"bihnz",0x1AC:"hbr",0x201:"nop",0x001:"lnop",0x00D:"rdch",0x10D:"wrch",0x00F:"rchcnt",0x1B8:"frest",0x1B9:"frsqest",0x3D4:"fi",0x1F6:"cwd",0x1F4:"cbd",0x1F5:"chd",0x1F7:"cdd",0x1D6:"cwx",0x1D4:"cbx",0x1D5:"chx",0x1D7:"cdx",0x1B0:"gb",0x1B4:"fsm",0x1B5:"fsmh",0x1B6:"fsmb",0x1B2:"gbb",0x1B1:"gbh",0x1F0:"orx",0x1DC:"rotqby",0x1DF:"shlqby",0x1DD:"rotqmby",0x1D8:"rotqbi",0x1DB:"shlqbi",0x1D9:"rotqmbi",0x1CC:"rotqbybi",0x1CF:"shlqbybi",0x1CD:"rotqmbybi",0x2B6:"xsbh",0x2AE:"xshw",0x2A6:"xswd",0x0D3:"absdb",0x0D2:"avgb",0x253:"sumb",0x2A5:"clz",0x2B4:"cntb",0x000:"stop",0x140:"stopd",0x3B8:"fesd",0x3B9:"frds",0x2CC:"dfa",0x2CE:"dfm",0x3CA:"fscrrd",0x3BA:"fscrwr",0x0C2:"cg",0x042:"bg",0x340:"addx",0x341:"sfx",0x342:"cgx",0x343:"bgx",0x1A0:"iret",0x3D0:"ceqb",0x2D0:"clgtb",0x250:"cgtb",0x002:"sync",0x003:"dsync",0x00C:"mfspr",0x10C:"mtspr",0x0C4:"mpyhha",0x34C:"mpyhhau",0x3CE:"mpyhhu"}
RI8 = {0x1D8:"cflts",0x1D9:"cfltu",0x1DA:"csflt",0x1DB:"cuflt"}
CH = {0:"RdEventStat",1:"WrEventMask",2:"WrEventAck",3:"RdSigNotify1",4:"RdSigNotify2",7:"WrDec",8:"RdDec",11:"RdEventMask",13:"RdMachStat",14:"WrSRR0",15:"RdSRR0",16:"MFC_LSA",17:"MFC_EAH",18:"MFC_EAL",19:"MFC_Size",20:"MFC_TagID",21:"MFC_Cmd",22:"MFC_WrTagMask",23:"MFC_WrTagUpdate",24:"MFC_RdTagStat",25:"MFC_RdListStallStat",26:"MFC_WrListStallAck",27:"MFC_RdAtomicStat",28:"WrOutMbox",29:"RdInMbox",30:"WrOutIntrMbox"}
def sx(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v
def dis(pc, w):
    o4, o7, o8, o9, o10, o11 = w >> 28, w >> 25, w >> 24, w >> 23, w >> 22, w >> 21
    rt, ra, rb, rc = w & 0x7f, (w >> 7) & 0x7f, (w >> 14) & 0x7f, (w >> 21) & 0x7f
    if o4 in RRR: return "%-8s r%d,r%d,r%d,r%d" % (RRR[o4], rc, ra, rb, w & 0x7f)
    if o7 in RI18:
        i = (w >> 7) & 0x3ffff
        return "%-8s r%d,0x%x" % (RI18[o7], rt, i) if RI18[o7] == "ila" else "%-8s" % RI18[o7]
    if o9 in RI16:
        n = RI16[o9]; i = (w >> 7) & 0xffff
        if n in ("br", "brsl", "brnz", "brz", "brhnz", "brhz", "lqr", "stqr"): return "%-8s r%d,0x%x" % (n, rt, (pc + sx(i, 16) * 4) & 0x3fffc)
        if n in ("bra", "brasl", "lqa", "stqa"): return "%-8s r%d,0x%x" % (n, rt, (i * 4) & 0x3fffc)
        return "%-8s r%d,0x%x" % (n, rt, i)
    if o8 in RI10: return "%-8s r%d,r%d,%d" % (RI10[o8], rt, ra, sx((w >> 14) & 0x3ff, 10))
    if o10 in RI8: return "%-8s r%d,r%d,%d" % (RI8[o10], rt, ra, (w >> 14) & 0xff)
    if o11 in RR:
        n = RR[o11]
        if n in ("rdch", "wrch", "rchcnt"): return "%-8s r%d,%s" % (n, rt, CH.get(ra, "ch%d" % ra))
        if n in ("shlqbyi","rotqbyi","shlqbii","rotqbii","rotqmbyi","rotqmbii","shli","shlhi","rotmi","rothmi","rotmai","rotmahi","roti","rothi"): return "%-8s r%d,r%d,%d" % (n, rt, ra, sx(rb, 7))
        if n in ("bi", "bisl", "biz", "binz", "bihz", "bihnz"): return "%-8s r%d,r%d" % (n, rt, ra)
        if n in ("stop",): return "stop     0x%x" % (w & 0x3fff)
        return "%-8s r%d,r%d,r%d" % (n, rt, ra, rb)
    return "?%08x" % w
