"""Reads a recording: run timer + a visual fingerprint of what you're looking at, 5x a second.
Only ever looks at pixels in a video file. Never touches Roblox."""
import os
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")       # one quiet thread: this runs next to a game
import base64, zlib
import cv2, numpy as np

cv2.setNumThreads(1)

HERE = os.path.dirname(os.path.abspath(__file__))
STEP_S = 0.2
DARK = 32               # out of 255
_orb = _clahe = None


def _tools():
    global _orb, _clahe
    if _orb is None:
        _orb = cv2.ORB_create(400, fastThreshold=8)
        _clahe = cv2.createCLAHE(3, (8, 8))
    return _orb, _clahe


class Feat:
    __slots__ = ("pts", "des", "thumb")

    def __init__(self, pts, des, thumb):
        self.pts, self.des, self.thumb = pts, des, thumb


def small_view(frame):
    """The part of a 1920x1080 picture without buttons and text, at the size everything below works with."""
    return cv2.resize(frame[90:840, 140:1620], (740, 375), interpolation=cv2.INTER_AREA)


def fingerprint_small(v):
    """v: the 740x375 view, colour or grey"""
    orb, clahe = _tools()
    g = v if v.ndim == 2 else cv2.cvtColor(v, cv2.COLOR_BGR2GRAY); top = float(np.partition(g[::6, ::6].ravel(), -390)[-390])      # one in twenty is brighter
    if top < DARK: g = np.clip(cv2.GaussianBlur(g.astype(np.float32), (0, 0), .8) * (120 / max(4., top)), 0, 255).astype(np.uint8)      # nearly black: smooth the speckle and turn up the light, or there's nothing to go by
    g = clahe.apply(g)
    k, d = orb.detectAndCompute(g, None)
    th = cv2.resize(g, (32, 16), interpolation=cv2.INTER_AREA).astype(np.float32)
    th -= cv2.GaussianBlur(th, (0, 0), 6)
    th /= np.linalg.norm(th) + 1e-6
    if d is None:
        d = np.zeros((0, 32), np.uint8)
    return Feat(cv2.KeyPoint.convert(k).reshape(-1, 2) if len(k) else np.zeros((0, 2), np.float32), d, th.ravel())


def fingerprint(frame):
    return fingerprint_small(small_view(frame))


# ---- comparing two views -------------------------------------------------
NEAR_BITS = 42


def _near(q, t):
    """For each row of q: distance to, and index of, its closest row in t."""
    d, i = cv2.batchDistance(q, t, cv2.CV_32S, normType=cv2.NORM_HAMMING, K=1)
    return d[:, 0], i[:, 0]


class Probe:
    """One view, prepared for being compared with many. Most wrong places are ruled out from a small sample
    of details, so the full comparison only runs on the few that could be right."""
    __slots__ = ("f", "s1", "s2")

    def __init__(self, f):
        self.f = f; self.s1, self.s2 = f.des[::8].copy(), f.des[4::8].copy()

    def hint(self, g):
        """Quick guess at how alike they are, 0 = ruled out."""
        if len(self.f.des) < 30 or len(g.des) < 30:
            return 0
        n = int((_near(self.s1, g.des)[0] < NEAR_BITS).sum())
        if n < 2:
            return 0
        n += int((_near(self.s2, g.des)[0] < NEAR_BITS).sum())
        return n if n >= 4 else 0

    def compare(self, g):
        """How many details line up (0 = different place)."""
        a, b = self.f, g
        d, i = _near(a.des, b.des); q = np.flatnonzero(d < NEAR_BITS)
        if len(q) < 14:
            return 0
        t, back = np.unique(i[q], return_inverse=True)
        q = q[_near(b.des[t], a.des)[1][back.ravel()] == q]   # it has to be each other's closest
        if len(q) < 14:
            return 0
        H, s = cv2.findHomography(a.pts[q], b.pts[i[q]], cv2.USAC_FAST, 5, maxIters=300, confidence=.99)
        if H is None or s is None or abs(H[2, 2]) < 1e-9:
            return 0
        h = H / H[2, 2]
        scale = abs(np.linalg.det(h[:2, :2])) ** .5
        n = int(s.sum())
        return n if .4 < scale < 2.5 and n >= 14 else 0


def similarity(a, b):
    """How many details line up between two views (0 = different place)."""
    p = Probe(a)
    return p.compare(b) if p.hint(b) else 0


# ---- timer -------------------------------------------------------------
# The timer's text shrinks to fit its box, so 0:32.90 is drawn bigger than 12:41.67 or 1:02:03.45. Each layout has
# fixed places for its digits: look exactly there, and only believe it if every place holds a clear digit.
_DIGITS = np.frombuffer(zlib.decompress(base64.b85decode(
    'c-n1PXINFo)^^X#-lxHVLlFcKOF#ug#a<GPO4LLV6%)lPipH9&UR!K2YBZLpR}%|C0Wp{mOkzO=(F7y0#4ZXbO^O`g98TSx`|F#%_o2ma5FVfRnVG$2*1O)d)^zIBi6967AcO$_hv=jXf(nn{fA0FP'
    'hZgqL0tv)Z)Z>$%86C8v;bmr=9^$D4pvL~#AP5}G@|-C*RwZo!!;Urbw!GC77GJV7TYm_bwpGVJ6YLkK`Kk@$GcA0@QZ>fBl5PBp1)c~%x0nKs&WL~n7<Ef<o*jrFHmA!GtMFuo8o*Dh|5v}>fUN@n'
    'Eh-hQ8w~`t%ObvtR{^{Nph*QBbF>%il0=I)KS1(4G9;H{&JBZoe&WRQgAkAo20eab`8yNf;7fvVwl6846}p{q3dON##8r_$)eA`w0rW|Bp>h^_FIVKh?}_Aj!2N_(sG5OB=L$k<sEh%iJ7E_~XTYIX'
    '1R)~~NvFhE3L_Lv2Yr9z#fw8!_`3j-J+e6d$z<Stloj$PVhli}j=I8gS4Kk3mlokgJOv~Wjwul6l->Z&E8$I>z2&uNVYz78YyjZ>JDfAQ4?Y_t_51B&;dC_s-HzM1$BW$XO84mnJew+=$$e=tXZ>}$'
    'JEfm=&MH<e(_yn<M3RYbyt8-3*Eda^B{f_!A8N*A**Utt+GrQ7In%U?^=_k2zGOI_vz48hVUVU_W&mB(;%`ziQulq@-$N#dL>Hj)3J3}g^7o>E49FBBfNQjos0Duu@roQ1Nws2<7h%wfbAKK81Z^0C'
    'J`3(ynLJ-Wv_Pa+)YgYgv-rC&BwTwz-}v-bv?vJqon094j5$@@$TE$*@Ox({f0;m&e{W)$mp|q*;*FNIDEfL+apr;vKd`MBzSPBs77yy&|1>9mLtaZzUI7Lb8TkVz{?W456*3X&oS5$mJGDC;##oGj'
    'x3HU?J76H<^jjDVKf{TC{$pOhjP@8I{eXUFB@DJ=$~;!M)qbrs?+hyx_;$o1eqe-K9k5Qs+t~jzPqI1VZ7dvP1-``Fm|{z-@4BCGFjxQa4a1C`dzR~n_837L{QO<6Y}*ia;1D6l3zR|E4S+6VR~^gF'
    'zml?LdJt0lrX73eR+WXO=_cc&r15HLOE~#ABaPLH<9LxZrjI5urdm?UTArSW|1dGVjuoo588C)MWIaDJsk?{PbHMIup1a&1QxJGY$M(`n>Ow`G;hP`NMA#G1&7G7@BfNKW;>&qZ4jG^b3DAGR3a{oN'
    '`2>Ul5<Umm<`;93D`ez(aC9~=<c*ZiOt@IB|GbPhAM$R0X5G|31^)VUbqj`9sz;r+iLclBk}a15fX4?v8oAp2eGznF*p9)e4b4rbhG~H-lCYk=`+WmzK08K@S|M^sl99Fi9PNgHi}!#GO{(K9858xg'
    'y1Cr=Rki5InxqFUmroF$%O4B&oEW#Z^g*Ce7ajb=L>~x<R))H-t>TSa{3r;B)}sfUbUOct(NIWsCzOPr7?s1aud-6p(o$2Tadafk5R>l<oYP{l+H6*<#bPd<M*<l4kj0MVcxAA)i6kccs;~F$+qZY`'
    'Ui=6D+cE&(g2vm=-_IWp<xgjwOOt@hQ!dq#9oLaolF^Yfx25IWxNvOMdtR=4>9OH*k<r4@4s+F?+agHmgxF>)%drfN)1b3tXAjAhM9;LkC+VNQKVj8nGsoYbr^Og>o3(vPPY;d8du(#O(DbdJB(caV'
    '5X&_Ft}Zs8<1U4`*rQkm2mHhed4qt9FOoMQh{TeR7X?}%2}2_<bKKS5pasDcBD-&@6l=D75w3+$?fFj3!6%I6r!iW2QYS+9QO4Cj9@jDTKSq0!GDZ;EMXwl+6KvNK0!iqSd)=IZS}P~=Z}K*Vs}#v6'
    'sECBMUmnReGWJKG`?_2TGzK64z{t;^GV~uYR13Wk2?5n>SEXRu6#$9WVgmqG#5s=59RZ290if<UCp;R{9>Z0}Nmh6?7PelD6d`_RdH&8QTmh&x5^bbCJ1=}J(5HGs0u7lr(wCx0r0%si$HrH#(gT88'
    'ef##gZ?>%6boAmYn_xLR0v}j+%*r|%-_+DL+E~GKWr{m?z59Rueq-ka9=o&l_O4MLQdK~{Gj-*z6Det_Ne5R=?XFX3L%MnU2L=TN1$OavbHzt%3Y61eOKxnFZh~l^3FScVI_&+yzGNE&AsO+__1iy>'
    '_h?;A;7oX^%*hrn@KOR(`c((7E@8yxibY<nTqO*1{<3o%^J<BYYaw1aG}~%<*dUaz@@)xM)IY^U|MGn?U-nrGhC=qecIL+|eJNC|@o`a2lW><Q-_&D4rBFWCTft!e%a+Ek!}W=kVp*J*LJh-~GDp^M'
    'Ew!LbtXLt>gR0s0=x4LNAvM2Ls8}t}gQ2HQrqg{WNY1Ge%U8*m*YXnX#w2$L(Z`j|<tq)?78r5CY+Bb12R!;1@An^RKevBZGS?&2BtqzuO7Zn)SQCk`Y)jP^Uy>vdwWLNYpYM(D`tx$y{2(v)TJE*$'
    'Ppn+ilWV7=HD|57RGV_r5CoB9ixb^<JS(fHtf;K4s;aDG1o}<+wOIY|h0B)Wv1Hlu6-gER>(o^Vp&Fg1!BZXvuSG9}vJLNeYoN=&n7k+f-_;6l2tYfU{;Nc&SnH!ipiAH3f)cJY!5g$MfKb9i`ssYH'
    '4paa`*6vw1KtpuMds<&VUo9Xyr0RAYBHGhUQCflsd^dK+%(%EX{5xx0Ad*Qp^-9Uh($X?%l-`)7k_BR6G0O|`;DypTD%nXZU-OMGo;-c}1dsDmm12Hfjaaatf4_ba;Sphd4YGElL-k@#Us<zp;ig;w'
    'dE6{q>8VuTl9<XAO|o*AdLX4DRDuC$lI_ed-N_cckU#66?y#oyq7V*asH7DF^vrbFZ){%pVWcOiB!9eL_+=~8P+IgL|J1xLDx@gMpqwTr%ku(bDLV0y4=I}*vhHMN_RWVi4nb(V7Vjgi2D*Td@W>$_'
    'tT<Xki%sW-%LYJ_!b9sFwDdmPT(ibq5=}V)NPm4-m+@R$SJ-yRn5ZFt^Wx1=7v{<r+RIL%FbrQzD-{4#owo}wBHC#fp6Gp(<?n^!X_SVPuL(k*`4v2!;)iJ!uxLt<3L>NlS#!fCyk3Fz3cQ<t_rl@L'
    'Yc?IbT#EH7wI3EDwE87uH&s{FHsCln<-F&CZyznrDzi!z4bN8H*)v)%bvw|1)Z%U5o;sa+^1mym;GzY}R;j%@cMT5i7KHUmKEGVV%3>_573iQ>ZA#mwFL(y!(`QWd=m6*vGwgrwajTF1T5$i;M`~9O'
    '0Nn=f_@lJZ&ah>3wF;){zUX{4%h=2{CAo20`Q~7kwYM#_u^?&n#350EQc|ISF5#h*eYAgasJ|LfQfq;4^8HIr@!`^5dKFf463I*7IbsycH+54XQW6CzM?v&K0ZsopLW^fXrIGCfeZH#XUoGw8uG3)I'
    'AxQ~@A!i-Tt>tkW_kO*8X1Go+YtXn`99L2BsLEJZU3h6ls20Zz8UL7bI#}9C(;Pz=A0C2jMw_bzru1I+PpMf26)a!9zbDQ!yNzu1o(~6xghWi(_<-S_e53*BKqFfcqgRn6rSo51$~*Q3LF%BHei2QP'
    '(izB+xioiiAR@o2VJfF#1;e&c!9Ux%2NMv)q%+OY;)IDUHY8hwqG*I>J>u+J14t>>kVlG*e=r)MF@MsI??WkkR7CbZ&oWmBBiQw5J#%-i0ml*PxvY@4eA$%*9?Ocjrp$>3ggVFFu=5XNv<PVWCpU8S'
    'zi*D4z5A}c*|@ViW(?^z?l&`UuPG~iLvz*XBQ*G?A#@v+{Je?93gNiFXS6#~Y9!r|`ClAMO-tG}tGBjA{(#!x7Ze;E6riVEj8Wo1@da>E4YW_`GTTt(<d~Rg(_)n|Ep}?Cme6c}Sor*TQE_o`$;;xR'
    'qN1lOyAaxAR+?s5>6L-Ubr$W|-wkN@l~+~Q)YKV`b@iquo@?0Z4^U{-z^H)(q6S6vANubCtMhN{527WaAsKe~4Og_#2Z6Sz)F#}f&B<Y?T}=ui)687KbPuI~RthD}r!QFhf$j*jbig=_$6d5>=SOSg'
    ')42}pyP=G$+ThpHtH?q-Jk!#gH(u2y+W3Vb@hRW1y9WeHStr*GJ}1oLy%?>l_LOlnCXZo~<fn?(BHD9hWphP>-qnfAUqyY+GVFz+6liz#XwC!Pvcn&>zjBXlbz<cL9aQX9;<tCYLo66awRV?MOM}1a'
    '{57hr1H;p(IZrv$q3)nPrdnCXy;<V}+IRNot2g57dAinyU2a>xH3@~$RJ)fYEO%#`9M?ur0JK}Hi{G_7AsBVYfY8g&&r1b5W<@#0{39t!6)=LJtsw*i*>~pp{YMXMoZrt~NsSQs&dVySX)rg`mSnFD'
    'Q_F`neEOFemrNqhbLJ<Tq{5w0$K+e-@{{o&%uBE4#rq%Yq~33TowIn?Ku@)M<X5GF<J(?Xvxny}&g21FEJ{?bQ#Rq&aD20qZu8ES201gTw^lX3j>cH*eZjfZT~>UwzVd&y<8VYw`de^r>x!2`sM=~2'
    '9*l-qn=+l;U$Z^&F{rT@9PF_kc%H|OTETv0mN!rjIPpd(N|5pbIV!7(w>&y9e$4SIu6lO}PI>^jPr7L3+4>hnCZ=Y0xC(+!0Fk{8z7_?X7@EcM0|W4rTPFzomfv+)E}qD)W<`7P-Y`;XH52Yy>Qct_'
    '=sV?jsUVhb4ZuRvKh5gMo}{Bl_r6~|XXtxlD4^L~CKk@}lq81=T=SB*><tE<$u{xQP<#q}4sz&qmdlI;{%2S|y|=6k0QzP*`J5;akipSuVTyVKpDdcaGzjYcYZe~Q)k{x(P!)5VcYOB_q!LS-%|B1^'
    '!5ZcjooQ;WO7w(ec(R$V&)+p;?6jTvCc%*rNdlyunrq=~Z;GCk)Y^H+&FOla;(*7*qfagP{Ynr_&rZ$sg>q7J>oa@%@zgUZ$F|RoG$2>+K<aTO?A|TVPp^WlU9wU|$#%DO*m8CxK)WocADOuGyKi?a'
    'ALpm^&ICeX>#x5unoM<7cfJ`eH`!Q-_P?^>!c*V`=j-%$wetJHni7_IvL|-R*4qxjc%%>J8W?$jX74WRsdwuVmtzy2&&Hvn+VGk;ZVXmoKI`Y>SJT7Y01=pG7jBM|AP6Hf8UFfUKn%#^#M7ZNtq9Lu'
    '4b4?kDPkmUAdiNUm_j7bu6QXn&2<BjS2-~`6ye?)A#Lnk!M@TL^!$YpvWMe*0ueybw*>kNf8e>hUZ_m;m9i{!oAS5F><k2Cd?8EUSlUxVYW+s7dnq`+#N_CHxL&js{&M)>k&GLKPM%$Zt6SB3XN)3C'
    'o0}{ShrOAzEOf&;MH{iHpw8y7HPt<>V4JHZ<ChXC)s0@V{ouh}Oa66@<!%j=-49h7gI_>kV8G(XJd=dqVSxfmSuprOy;%F17i?|RA<%qWz;Jo*se!A0k)C9RWtauyj;_#!A>93basfYgW(-ry9@VHl'
    'x(rMF{;@?c|29=GQ^RfQcfaJ_E;cb-?dgf0N|EZmz695k0&ObzPlWQ^39#Q@)mJ?)_<6%v{C45eQfla`4a+}yzn`B*7I7tUXuW;B+%+U<Et*_56CEB!{|{JB^{@')), np.uint8).reshape(10, 600).astype(np.float32)
_DIGITS = _DIGITS - _DIGITS.mean(1, keepdims=True); _DIGITS /= np.linalg.norm(_DIGITS, axis=1, keepdims=True)
PITCH, SEP, MIDDLE = 20.7, 9.0, 142.9     # digit spacing, colon/dot spacing and centre of the text at the biggest size


def _places(groups):
    x, out = 0.0, []
    for g in groups:
        for _ in range(g): out.append(x + PITCH / 2); x += PITCH
        x += SEP
    return [o - (x - SEP) / 2 for o in out]


# name: (digit places around the middle, size, height of the middle line inside hud[4:52])
LAYOUTS = {"m": (_places((1, 2, 2)), 1.0, 24.3), "mm": (_places((2, 2, 2)), .872, 25.6),
           "h": (_places((1, 2, 2, 2)), .722, 26.6), "hh": (_places((2, 2, 2, 2)), .635, 27.0)}
_last = "m"


def _slots(grey, layout, dx, dy, zoom=1.0):
    pl, k, cy = LAYOUTS[layout]; k *= zoom
    # the whole text once, drawn at the size of the examples, then cut into digits
    w = int(pl[-1] - pl[0]) + 34
    im = cv2.warpAffine(grey, np.float32([[k, 0, MIDDLE + dx - k * (w - 1) / 2], [0, k, cy + dy - k * 14.5]]), (w, 30),
                        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    c = (w - 1) / 2; S = np.stack([im[:, int(round(c + p - 9.5)):][:, :20].ravel() for p in pl]).astype(np.float32)
    S -= S.mean(1, keepdims=True); n = np.linalg.norm(S, axis=1)
    if n.min() < 150: return None, 0.0                       # an empty place
    m = (S @ _DIGITS.T) / n[:, None]
    return m.argmax(1), float(m.max(1).min())


def _same(grey, layout):
    """Six times the same round digit is 00:00.00, whatever font it's in"""
    pl, k, cy = LAYOUTS[layout]; w = int(pl[-1] - pl[0]) + 34
    im = cv2.warpAffine(grey, np.float32([[k, 0, MIDDLE - k * (w - 1) / 2], [0, k, cy - k * 14.5]]), (w, 30), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    f = lambda p: cv2.getRectSubPix(im, (18, 28), ((w - 1) / 2 + p, 14.5)); a = [f(p) for p in pl]
    return min(cv2.matchTemplate(cv2.copyMakeBorder(x, 1, 1, 1, 1, cv2.BORDER_REPLICATE), a[0], cv2.TM_CCOEFF_NORMED).max() for x in a[1:]) > .85


def read_timer(hud):
    """-> seconds, or 'lobby' when it shows 00:00.00, or None if unreadable. hud: the 240x90 strip"""
    global _last
    grey = hud[4:52].min(axis=2); best, bd, bl = 0.0, None, None
    for l in sorted(LAYOUTS, key=lambda x: x != _last):
        d, s = _slots(grey, l, 0, 0)
        if s > best: best, bd, bl = s, d, l
        if s > .88: break
    if bl is None or best < .45: return None
    if best <= .88:                                          # close: nudge it
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            d, s = _slots(grey, bl, dx, dy)
            if s > best: best, bd = s, d
    if best < .74: return "lobby" if best > .55 and bl == "mm" and not any(bd) and _same(grey, bl) else None
    ds = [int(x) for x in bd]
    if ds[-4] > 5 or (bl[0] == "h" and ds[-6] > 5): return None   # 0:75 isn't a time
    _last = bl
    if bl == "mm" and not any(ds): return "lobby"
    t = ds[-1] / 100 + ds[-2] / 10 + ds[-3] + ds[-4] * 10; r = ds[:-4]
    if bl[0] == "h": return int("".join(map(str, r[:-2]))) * 3600 + (r[-2] * 10 + r[-1]) * 60 + t
    return int("".join(map(str, r))) * 60 + t


# ---- the strip at the top middle: timer + tower name ---------------------
SCALES = (1, .75, 1.333, 1.25, 1.5, 2, .667, 1.75, .8)


class Layout:
    """Finds how big the on-screen text is (it depends on the monitor), then cuts out the same strip every time."""

    def __init__(self):
        self.scale, self.seen, self.i, self.maybe = 1, 0, 0, None

    def cut(self, frame, k):
        h, w = frame.shape[:2]
        if k == 1:
            return frame[0:90, w // 2 - 120:w // 2 + 120]
        a = frame[0:int(90 * k), max(0, int(w / 2 - 120 * k)):int(w / 2 + 120 * k)]
        return cv2.resize(a, (240, 90), interpolation=cv2.INTER_AREA if k > 1 else cv2.INTER_CUBIC)

    def __call__(self, frame):
        """-> strip, timer value"""
        hud = self.cut(frame, self.scale); v = read_timer(hud)
        if v is not None:
            self.seen = min(50, self.seen + 1)
        elif self.seen < 5:
            # one other size per picture; it takes two readings that fit together before a size is believed
            k = self.maybe[0] if self.maybe else SCALES[self.i % len(SCALES)]
            h2 = self.cut(frame, k) if k != self.scale else hud; v2 = read_timer(h2) if k != self.scale else None
            if v2 is None: self.maybe = None; self.i += 1
            elif self.maybe and (v2 == self.maybe[1] == "lobby" or (isinstance(v2, float) and isinstance(self.maybe[1], float) and -.001 <= v2 - self.maybe[1] < 3)):
                self.scale, hud, v, self.maybe, self.seen = k, h2, v2, None, 1
            else: self.maybe = (k, v2)
        return hud, v


def view1080(frame):
    """Roblox shows the same height of world on any screen, so scale by height and cut/pad the sides."""
    h, w = frame.shape[:2]
    if (h, w) == (1080, 1920):
        return frame
    f = cv2.resize(frame, (max(1, round(w * 1080 / h)), 1080), interpolation=cv2.INTER_AREA)
    d = f.shape[1] - 1920
    if d > 0:
        return f[:, d // 2:d // 2 + 1920]
    if d < 0:
        return cv2.copyMakeBorder(f, 0, 0, -d // 2, -d - (-d // 2), cv2.BORDER_CONSTANT)
    return f


# ---- tower name ----------------------------------------------------------
def name_strip(hud):
    return hud[54:77].copy()


def name_mark(strips):
    """The name stays still while the world behind it moves, so the still pixels spell it out.
    -> (mark, how much the background moved)"""
    sd = np.asarray(strips, np.float32).std(0).max(-1)
    m = np.exp(-sd / 12); m = m - cv2.GaussianBlur(m, (0, 0), 9); m = cv2.GaussianBlur(m, (0, 0), .7)
    return m / (np.linalg.norm(m) + 1e-6), float(np.median(sd))


def name_score(a, b):
    return max(float((a * np.roll(np.roll(b, dx, 1), dy, 0)).sum()) for dx in (-1, 0, 1) for dy in (-1, 0, 1))


def read_name(strips):
    """Best mark from a stretch of play, or None if the picture was too still or there is no name."""
    ms = []
    for i in range(0, max(1, len(strips) - 19), 10):
        w = strips[i:i + 20]
        if len(w) < 12:
            break
        m, q = name_mark(w)
        if q > 28:
            ms.append(m)
        if len(ms) >= 8:
            break
    if not ms:
        return None
    # a real name gives the same strong shape again and again, passing scenery doesn't:
    # take the window most others agree with, and average only those
    if len(ms) > 1:
        A = np.array([[name_score(a, b) for b in ms] for a in ms]); c = int(np.argmax((A >= .8).sum(1) + A.mean(1) * .1))
        same = [m for m, x in zip(ms, A[c]) if x >= .8]
        if len(same) < 2 or len(same) < len(ms) * .3:
            return None
        ms = same
    a = np.mean(ms, 0); a /= np.linalg.norm(a) + 1e-6
    return a if a.max() > .045 else None


NAME_MATCH = .86


def thumb_jpg(v):
    return cv2.imencode(".jpg", cv2.resize(v, (480, 270), interpolation=cv2.INTER_AREA), [1, 72])[1].tobytes()


def thumb_small(v):
    return cv2.imencode(".jpg", cv2.resize(v, (480, 243), interpolation=cv2.INTER_AREA), [1, 72])[1].tobytes()


_looked = 0


def look_small(hud, view, layout_scale_ok=True):
    """Same as look(), for a capture that already delivers the two pieces: the 240x90 strip around the top middle
    and the 740x375 view (what small_view() gives). A picture is only kept for one view in five.
    layout_scale_ok=False: the strip isn't at the right size yet, so don't try to read the timer from it."""
    global _looked
    _looked += 1
    return dict(timer=read_timer(hud) if layout_scale_ok else None, strip=name_strip(hud), feat=fingerprint_small(view),
                jpg=thumb_small(view) if _looked % 5 == 1 else b"")


KEYS = ((90, 848, 150, 908, 9, 228), (12, 930, 72, 988, 9, 224), (90, 930, 150, 988, 9, 226), (168, 930, 228, 988, 9, 226), (90, 1008, 228, 1066, 7, 221))


def moving(f):
    """Is W, A, S, D or space down on the game's key display? None if the display can't be seen."""
    h, w = f.shape[:2]
    if h != 1080: return None
    c = cv2.resize(f[840:1080, :240], (80, 80), interpolation=cv2.INTER_AREA).min(axis=2); on = False
    for a, b, e, d, n, cut in KEYS:
        t = c[(b - 840) // 3 + 1:(d - 840) // 3, a // 3 + 1:e // 3].ravel(); v = np.partition(t, -n)[-n:].mean()
        if v < 175: return None
        on |= bool(v >= cut)
    return on


_words = None
_sure = np.packbits(np.ones((26, 200), bool))      # the word itself was found


def mode_word(f):
    """Looks for "Practicing" or "All-jumping" under the tower's name by the shape of the letters: along the whole word they have to be
    blue and stand out from the black line around them. What's behind it doesn't matter, not even something in the same blue."""
    global _words
    c = f.shape[1] // 2; p = f[72:112, c - 80:c + 80, :3]; q = p.astype(np.float32); blue = q[..., 0] - q[..., 2]
    if (blue > 60).sum() < 200: return False
    if _words is None:
        x = np.unpackbits(np.load(os.path.join(os.path.dirname(__file__), "words.npy"))); x = x[:len(x) // 8400 * 8400].reshape(-1, 42, 200); _words = []
        for a, b in zip(x[::2], x[1::2]):
            h = np.flatnonzero(a.any(0)); v = np.flatnonzero(a.any(1)); y0, y1, x0, x1 = v[0] - 1, v[-1] + 2, h[0] - 1, h[-1] + 2; cut = np.linspace(x0, x1, 7).astype(int)
            ks = [(a[y0:y1, m:n].astype(np.float32), b[y0:y1, m:n].astype(np.float32), m - x0) for m, n in zip(cut, cut[1:])]
            _words.append((y1 - y0, x1 - x0, [(k / max(1, k.sum()), k / max(1, k.sum()) - r / max(1, r.sum()), o) for k, r, o in ks]))
    top = p.max(2).astype(np.float32); H, W = top.shape
    for n, (h, w, ks) in enumerate(_words):
        ny, nx = H - h + 1, W - w + 1; ok = np.ones((ny, nx), bool); tot = 0
        for ink, edge, o in ks:
            g = slice(o, o + nx + ink.shape[1] - 1); d = cv2.matchTemplate(top[:, g], edge, cv2.TM_CCORR); ok &= (d > 38) & (cv2.matchTemplate(blue[:, g], ink, cv2.TM_CCORR) > 70); tot = tot + d
            if not ok.any(): break
        else:
            if (tot[ok] / len(ks)).max() > 65:
                if n: _words.insert(0, _words.pop(n))
                return True
    return False


def blue_text(f):
    """The light blue words under the tower's name (practice and all jump mode). -> where the letters are, as bits, or None.
    Light blue with a dark outline around it, so blue walls don't count."""
    if f.shape[0] != 1080: return None
    if mode_word(f): return _sure
    c = f.shape[1] // 2; p = f[78:104, c - 100:c + 100, :3].astype(np.int16); b, g, r = p[..., 0], p[..., 1], p[..., 2]
    m = (b > 170) & (g > 120) & (b - r > 90) & (g - r > 40)
    n = int(m.sum())
    if n < 150 or n > 1700: return None
    dark = (p.max(2) < 95).astype(np.uint8); near = cv2.dilate(dark, np.ones((5, 5), np.uint8)) > 0
    if (m & near).sum() < .75 * n: return None
    x = np.flatnonzero(m.any(0)); y = np.flatnonzero(m.any(1))
    if x[-1] - x[0] < 35 or y[-1] - y[0] < 8 or abs((x[0] + x[-1]) / 2 - 100) > 8: return None        # it's always centred
    return np.packbits(m)


class Mode:
    """Tells when that text is really there: the same letters have to stay put for a few pictures in a row."""

    def __init__(self): self.last = []; self.on = False; self.off = 0

    def step(self, b):
        """-> whether you're in practice or all jump mode"""
        if b is None:
            self.off += 1; self.last = self.last[-3:]
            if self.off >= 5: self.on = False; self.last = []
            return self.on
        m = np.unpackbits(b).astype(bool); same = sum((m & o).sum() > .6 * (m | o).sum() for o in self.last); self.last = self.last[-3:] + [m]
        if same >= 2 or self.on and same: self.on = True; self.off = 0
        return self.on


def noclip(f):
    """Practice mode's toolbar has the tool you're holding inside a thick light blue frame. Noclip is the first of the five.
    -> whether noclip is on"""
    if f.shape[0] != 1080: return False
    c = f.shape[1] // 2; p = f[985:1080, c - 200:c - 60, :3].astype(np.int16); b, g, r = p[..., 0], p[..., 1], p[..., 2]
    m = (b > 215) & (b - r > 70) & (b - g > 60) & (r > 85) & (g > 95)            # the frame is one flat color
    s = m[20:90, 19:89]; ring = np.ones((70, 70), bool); ring[8:-8, 8:-8] = False; ring[:9, :12] = False; edge = s[ring].mean(); inside = s[14:-14, 14:-14].mean()
    return bool(edge > .72 and inside < .35)


def look(frame, layout):
    """Everything needed from one picture. A thumbnail is only kept for one in five (about one a second)."""
    global _looked
    _looked += 1
    hud, timer = layout(frame); v = small_view(view1080(frame))
    return dict(timer=timer, strip=name_strip(hud), feat=fingerprint_small(v), go=moving(frame), blue=blue_text(frame), clip=noclip(frame), jpg=thumb_small(v) if _looked % 5 == 1 else b"")


def read_video(path, progress=lambda f: None):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise ValueError("That file could not be opened as a video.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 60
    total = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
    out, i, nxt, lay = [], 0, 0.0, Layout()
    while cap.grab():
        t = i / fps
        if t >= nxt - 1e-6:
            nxt += STEP_S
            ok, f = cap.retrieve()
            if ok:
                out.append(dict(look(f, lay), t=t))
        i += 1
        if i % 60 == 0:
            progress(min(1, i / total))
    if not out:
        raise ValueError("No frames could be read from that video.")
    return out
