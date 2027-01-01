"""Reads a recording: run timer + a visual fingerprint of what you're looking at, 5x a second.
Only ever looks at pixels in a video file. Never touches Roblox."""
import json, os
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")       # one quiet thread: this runs next to a game
import base64, zlib
import cv2, numpy as np

cv2.setNumThreads(1)

HERE = os.path.dirname(os.path.abspath(__file__))
STEP_S = 0.2
DARK = 32               # out of 255
_orb = _clahe = None
# your character stands in the middle. It looks different for everyone and isn't part of the place, so its details don't count
_YOU = np.full((375, 740), 255, np.uint8); cv2.ellipse(_YOU, (410, 262), (70, 112), 0, 0, 360, 0, -1)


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
    k, d = orb.detectAndCompute(g, _YOU)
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
_CTT = np.frombuffer(zlib.decompress(base64.b85decode(        # Community Top Towers writes them thinner
    'c-rk)E41V&6l{q^Mk0~O$jC@!WMpJyBr+0-jEqDgkw_%6Wy_Hx_X7Enw`b>^?RATpdDRepb#K+>_4>O;8s71SpcAQ@X))F;Q(GNSuY<S7`e1sJA>2E!I3tux?*<$p)M!7^_$5R~XWIBbGI>>RA7|2wIJ#b4k'
    'GC)5&aDj$=&Y`f6|mKH=v9qgl5?HXkJXFJemYk5!jqrLiz+|h6C1puFShvp#8BrK23Y*+iMfca1-8b1zQaX7djDP@zZX|@n^)3TCA>J-7ylygi(BY{<<+9rm}Z|CHO6xIgQ>X1ZRqF~%b(RPdhN$Mq~D?Al0'
    'eifxf}eqUA+-K?}c{jHsXc3G*++L8pV&LBGwC~l;|0{5&`21<JUJEB2|gdPIUK4sz&&aA~#A7=JV@@p?2|BF5$w5S2fwCtEVeRfRtl{@4U&YD6svA|Hu9rBi%TTlYUz<jzgDzK(*9b8yB2`f9D*ybQJU6#IO'
    '+_;j^LdaH?*3TVL{3Rrg}idQ}tOP(=IH2WPGGZzmGVQLTbkL(5p*N%xj<d5CM(5{zOagUdOIwCvy~m0?c%xU3xFabe|}ARW{NhWkA*uZ;CGEwF1YJkH;(_5H9QxZQ9MCb$D9?=v7aLo&UOBr+I&hp6zn2tq2'
    'X?(g5H(*q)-H3d|S)(%BL56%`_s-6RJXFpbsN8?r03Kwi-)Yb%Sui_`GVoUOKW!0C6^)s*33cM1W{w=RS(}G_TulVfV>B`}<6yJH(+boVZUd=)N39s-^yc)eMIds*H{i>!5hfqZbt$SsbLj+JgNvT!~OgKg&'
    'zSy`ow_KEgG;Pbf0c2!m#W~}44WdjQaIdB<F9g(cD5a&kDfyxC5kuF$ER98VM=x`@sF$!uJ?w6zGbvW1P`Gs-I^K=S`XxmJZp3Oq2G<qDaBlG~JpClqqULG8-z{TRRrQ@*b){ED9@<KW>4yyAyCU>E`>Vv7^'
    ';2SWw#K;|Rt-jh8MtC_WoyT8o(C9gN7CG|YI2gI8-_a_Q_B?t^I>A3UokqHM2QO)mr=iN7;3f7N$JGEooysOFu347U+x&(vz;22T5tSRGlHmm2d#3`;bRsxQb=glY|X)883XjC&Cy01MB6ZYKULS2_x`6C2;'
    'zhFq#Njy2;X29rtH#47C52g(dHD@xDOxi_GTxVbBgJkdT(hgV2~`1w&$MphkW$!vC9D@4ASf*rlCE`3a<xXt%qhe(+U_|;5tvEfSA?^jC-@9iP?e<I;234xo1~N%uPtSg!L^xlV?baK$rMNEhMb+fNO1^SNz'
    '1lxEo$vD%3@59V3lbmmC&iRlt;6HWW1~B*s*o_I3f^&ih$=le2NfXRz#$u%dC_6Eq_2Af!?fj61&OEBxJj1!2;*%{3)r*3aOumbtI@i7T$M5`y|=PY7{t!!kf@HiPnhB3TUVNRtv`(k%&tIG>KNz;&D_7D%P'
    'eQRyC%ajluo)6TUOI`07d(+rhjJI-<*IoT_*i8Ql;B?GTyqC~7Ep*~u~FicS^A_#U#N-dIf(!qo%=tRDa84sbcQIClHd``WtL{PEz`@By{gSt^Sk#X;HACWI@{3VpwtI^>ymdCNMz;Jp<kcKGyh}+{}poq-6'
    '3cuM*e9YI7vu!kkPK_N0?e^;y1BgvPsi=cSo&{k%s>rMErts)%yu#p)&c;}k)77=jaIxUW{n_5X(jiqq#=UiONOkh-%vA`y&s=yA#7${=L6_X4TW20lC3dUIZcjr)l`D-8>aG5RZup08umw?-E-DeA>{c44_'
    '_Z=3>LthCwcFr+>h_p)d`?=g&q>GhVpBw`DIF+;&%pj0`73>Ud-Ls>b(?QL(iLt~wgM{v>56ZGV%~aaXf(!4$OQ{i5Ic$T2(vk)cPVb|X_^}oi?zGFkz~H3eW!)DjY`07?^n?*8GGD6s<S%-pQE<>LGVVFsy'
    'YZ?vyLsJv>6w>H2Hz8o~_dh*c|6~FOTcVc$ba4%rADZUAsm};r+C1Rb0HtJ*QW_v*~@!sf*E1`Q`qW2D=AFK#6({C(uD2S6*NpVmFtcb(N&dc*$XqG-KMD+40unQa-DC<JPGIYsSI2ZxTVEX3;C`chPVd+gj'
    'm%lWzwdY^u_?f9(MaM-{x%YEwa=Rd;A(<`vM&ySc%K?^uVLka}3d7U~ddGVu!GTIMqE8j|3KQ*jS^bcQ74{@5|TPoDOrPx-I8o;^Hm2H;hF$HGUXchU2GvYOt%;``*}*ZMTF;RCl5?_;ZG5ffUciOJ}ki1cH'
    'vSf$9TrosiI=2>YoH|d=<9m4Yd{rmR^D#`o?n(H0b@HSdgnDN}zrqV<`#2p?tA4wYyDHqfiw^lFdtWbU0D|pXHaYlrd`Ap$$#G7mrq1Z7J%0X~fZhy~+_NsJOV0-u|zovqJ0VZu)l>')), np.uint8).reshape(10, 600).astype(np.float32)
_CTT = _CTT - _CTT.mean(1, keepdims=True); _CTT /= np.linalg.norm(_CTT, axis=1, keepdims=True)
PITCH, SEP, MIDDLE = 20.7, 9.0, 142.9     # digit spacing, colon/dot spacing and centre of the text at the biggest size


def _places(groups, sep=SEP):
    x, out = 0.0, []
    for g in groups:
        for _ in range(g): out.append(x + PITCH / 2); x += PITCH
        x += sep
    return [o - (x - sep) / 2 for o in out]


# name: (digit places around the middle, size, height of the middle line inside hud[4:52])
LAYOUTS = {"m": (_places((1, 2, 2)), 1.0, 24.3), "mm": (_places((2, 2, 2)), .872, 25.6),
           "h": (_places((1, 2, 2, 2)), .722, 26.6), "hh": (_places((2, 2, 2, 2)), .635, 27.0)}
LAYOUTS.update({"c" + n: (_places(g, 7.56), .8315, 23.75) for n, g in (("mm", (2, 2, 2)), ("mmm", (3, 2, 2)), ("h", (1, 2, 2, 2)), ("hh", (2, 2, 2, 2)))})       # c: the ones of Community Top Towers
_last = "m"


def _slots(grey, layout, dx, dy, zoom=1.0):
    pl, k, cy = LAYOUTS[layout]; k *= zoom; dig, dx = (_CTT, dx - 10) if layout[0] == "c" else (_DIGITS, dx)
    # the whole text once, drawn at the size of the examples, then cut into digits
    w = int(pl[-1] - pl[0]) + 34
    im = cv2.warpAffine(grey, np.float32([[k, 0, MIDDLE + dx - k * (w - 1) / 2], [0, k, cy + dy - k * 14.5]]), (w, 30),
                        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    c = (w - 1) / 2; S = np.stack([im[:, int(round(c + p - 9.5)):][:, :20].ravel() for p in pl]).astype(np.float32)
    S -= S.mean(1, keepdims=True); n = np.linalg.norm(S, axis=1)
    if n.min() < 150: return None, 0.0                       # an empty place
    m = (S @ dig.T) / n[:, None]
    return m.argmax(1), float(m.max(1).min())


def _same(grey, layout):
    """Six times the same round digit is 00:00.00, whatever font it's in"""
    pl, k, cy = LAYOUTS[layout]; w = int(pl[-1] - pl[0]) + 34; mid = MIDDLE - 10 * (layout[0] == "c")
    im = cv2.warpAffine(grey, np.float32([[k, 0, mid - k * (w - 1) / 2], [0, k, cy - k * 14.5]]), (w, 30), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    f = lambda p: cv2.getRectSubPix(im, (18, 28), ((w - 1) / 2 + p, 14.5)); a = [f(p) for p in pl]
    return min(cv2.matchTemplate(cv2.copyMakeBorder(x, 1, 1, 1, 1, cv2.BORDER_REPLICATE), a[0], cv2.TM_CCOEFF_NORMED).max() for x in a[1:]) > .85


def game():
    """Which game the last timer that could be read belongs to"""
    return "ctt" if _last[0] == "c" else "tea"


def fit(hud):
    """How well the digits fit at this size, 0 to 1"""
    grey = hud[4:52].min(axis=2); return max(_slots(grey, l, 0, 0)[1] for l in LAYOUTS)


def read_timer(hud):
    """-> seconds, or 'lobby' when it shows 00:00.00, or None if unreadable. hud: the 240x90 strip"""
    global _last
    grey = hud[4:52].min(axis=2); best, bd, bl = 0.0, None, None
    for l in sorted(LAYOUTS, key=lambda x: (x != _last, (x[0] == "c") != (_last[0] == "c"))):
        if best >= .74 and (l[0] == "c") != (bl[0] == "c"): break          # the other game's
        d, s = _slots(grey, l, 0, 0)
        if s > best: best, bd, bl = s, d, l
        if s > .88: break
    if bl is None or best < .45: return None
    if best <= .88:                                          # close: nudge it
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            d, s = _slots(grey, bl, dx, dy)
            if s > best: best, bd = s, d
    if best < .74: return "lobby" if best > .55 and bl in ("mm", "cmm") and not any(bd) and _same(grey, bl) else None
    ds = [int(x) for x in bd]; hours = "h" in bl
    if ds[-4] > 5 or (hours and ds[-6] > 5): return None   # 0:75 isn't a time
    _last = bl
    if bl in ("mm", "cmm") and not any(ds): return "lobby"
    t = ds[-1] / 100 + ds[-2] / 10 + ds[-3] + ds[-4] * 10; r = ds[:-4]
    if hours: return int("".join(map(str, r[:-2]))) * 3600 + (r[-2] * 10 + r[-1]) * 60 + t
    return int("".join(map(str, r))) * 60 + t


# ---- the game's own buttons and text --------------------------------------
# The game draws them equally big on every screen, times the display scaling in Windows. So next to the world, which always fills the
# height, they come out at a different size on nearly every PC. They stay in their corners, so one number is enough: how many
# pixels here are one pixel on the screen all of this was made on (1440 high at 150%).
DPI = (1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 3, 3.5)


class Layout:
    """Finds how big the on-screen text is, by trying to read the timer at every size, then cuts out the same pieces every time."""

    def __init__(self, native=None, scale=1):
        """native: how high the window really is, scale: what it was last time"""
        self.native, self.scale, self.seen, self.miss, self.i, self.maybe, self.sizes, self.canvas = native, scale, 0, 0, 0, {}, None, None

    def cut(self, frame, k):
        h, w = frame.shape[:2]
        if k == 1:
            return frame[0:90, w // 2 - 120:w // 2 + 120]
        return patch(frame, k, w / 2 - 120 * k, 0, 240, 90)

    def tries(self, h):
        """Every size worth trying in a picture this high, likely ones first"""
        a = [d * h / (self.native or h) / 1.125 for d in DPI] + [h / 1080]; b = list(h / 1080 * .42 * 1.018 ** np.arange(100))
        return [1.0 if abs(k - 1) < .004 else float(k) for k in a + b if 100 * k < h * .5]

    def __call__(self, frame):
        """-> strip, timer value"""
        hud = self.cut(frame, self.scale); v = read_timer(hud)
        if v is not None:
            self.seen = min(50, self.seen + 1); self.miss = 0; self.maybe = {}; return hud, v
        self.miss += 1
        if self.seen < 5 or self.miss > 150:
            # a few sizes per picture. It takes two readings that fit together before one is believed
            if self.sizes is None: self.sizes = self.tries(frame.shape[0])
            n = len(self.sizes); m = 12 if self.seen < 5 and self.miss < 300 else 3; ks = list(self.maybe) + [self.sizes[(self.i + a) % n] for a in range(m)]; self.i = (self.i + m) % n; new = {}
            for k in ks:
                if k == self.scale or k in new: continue
                h2 = self.cut(frame, k); v2 = read_timer(h2); old = self.maybe.get(k)
                if v2 is None: continue
                if old is not None and (v2 == old == "lobby" or isinstance(v2, float) and isinstance(old, float) and -.001 <= v2 - old < 3):
                    known = [x for x in self.sizes[:len(DPI) + 1] if abs(x / k - 1) < .03]
                    k = max((fit(self.cut(frame, x)) + .15 * (x in known), x) for x in [k * z for z in (.98, .99, 1, 1.01, 1.02)] + known)[1]
                    self.scale, self.maybe, self.seen, self.miss = k, {}, 1, 0; return self.cut(frame, k), v2
                new[k] = v2
            self.maybe = new
        return hud, v

    def hud(self, frame):
        """The same pieces where and how big they'd be on a 1920x1080 picture"""
        h, w = frame.shape[:2]; k = self.scale
        if k == 1 and h == 1080: return frame
        if self.canvas is None: self.canvas = np.zeros((1080, 1920, 3), np.uint8)
        c = self.canvas
        bars = ((780, 890, 360, 76, w / 2 - 180 * k, h - 190 * k), (780, 780, 360, 76, w / 2 - 180 * k, h * .8597 - 38.5 * k)) if game() == "ctt" else \
            ((842, 856, 236, 68, w / 2 - 118 * k, h - 224 * k), (842, 696, 236, 68, w / 2 - 118 * k, h * .824 - 34 * k))          # it isn't known which way it moves on other screens, so both
        for x, y, a, b, fx, fy in bars + ((800, 0, 320, 120, w / 2 - 160 * k, 0), (0, 840, 400, 240, 0, h - 240 * k), (740, 975, 440, 105, w / 2 - 220 * k, h - 105 * k)): c[y:y + b, x:x + a] = patch(frame, k, fx, fy, a, b)
        q = c[:120, 800:1120]; c[:120, 800:1120] = cv2.addWeighted(q, 1.8, cv2.GaussianBlur(q, (0, 0), 1.2), -.8, 0)      # resizing blurs the small words
        return c


def patch(f, k, x, y, w, h):
    """The w x h piece that starts at x, y, when everything in the picture is k times as big. Black where the picture ends"""
    x0, y0 = int(round(x)), int(round(y)); x1, y1 = int(round(x + w * k)), int(round(y + h * k)); H, W = f.shape[:2]
    a = f[max(0, y0):min(H, y1), max(0, x0):min(W, x1)]; pad = (max(0, -y0), max(0, y1 - H), max(0, -x0), max(0, x1 - W))
    if any(pad): a = cv2.copyMakeBorder(a, *pad, cv2.BORDER_CONSTANT)
    return cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA if k > 1 else cv2.INTER_CUBIC)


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

# The Eternal Abyss writes it in letters that are known, so a short name can be looked for directly, also when nothing behind it moves
_letters = {}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "name-tower.json")) as _f: _closer = {k[0] + c: int(k[2:]) for k, v in json.load(_f).items() for c in v}      # letters that go closer together, in thousandths


def _spell(short):
    """-> (where it's written on the strip, 0 to 1, and the box around it)"""
    if short not in _letters:
        from PIL import Image, ImageDraw, ImageFont
        F = ImageFont.truetype(os.path.join(os.path.dirname(__file__), "name-tower.ttf"), 163, layout_engine=ImageFont.Layout.BASIC); i = Image.new("L", (1920, 184), 0); x = [0.0]
        for a, b in zip(short, short[1:] + " "): x.append(x[-1] + F.getlength(a) + _closer.get(a + b, 0) * .163)
        for a, z in zip(short, x): ImageDraw.Draw(i).text((960 - x[-1] / 2 + z, 120), a, font=F, fill=255, anchor="ls")
        a = cv2.resize(np.array(i), (240, 23), interpolation=cv2.INTER_AREA).astype(np.float32) / 255; x = np.flatnonzero(a.max(0) > .3)
        _letters[short] = (a, slice(max(0, x[0] - 5), min(240, x[-1] + 6))) if len(x) > 8 and x[0] > 2 and x[-1] < 237 else None
    return _letters[short]


def reads(strip, short):
    """How well that fits what's written there, 0 to 1"""
    m = _spell(short)
    if m is None or (m[0] > .85).sum() < 6: return 0.0
    a, box = m; q = a[1:21, box]; best = 0.0; core = a > .85; q = q - q.mean(); q = q / np.linalg.norm(q)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            t = np.roll(strip[..., :3], (-dy, -dx), (0, 1)).astype(np.float32); p = np.exp(-np.abs(t[1:21, box] - np.median(t[core], 0)).max(-1) / 40)      # how much each spot has the color of the letters
            p = p - p.mean(); best = max(best, float((p * q).sum() / (np.linalg.norm(p) + 1e-3)))
    return best


def alike(short, names):
    """The names that could be taken for this one"""
    m = _spell(short); out = []
    if m is None: return out
    n = lambda x: (x - x.mean()) / (x.std() + 1e-6)
    for r in names:
        o = _spell(r) if r != short else None
        if o is not None and abs((o[1].stop - o[1].start) - (m[1].stop - m[1].start)) < 22:
            w = slice(min(m[1].start, o[1].start), max(m[1].stop, o[1].stop))
            if float((n(m[0][:, w]) * n(o[0][:, w])).mean()) > .45: out.append(r)
    return out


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


# -- Community Top Towers: it has a clock next to the timer, and tools instead of it in practice mode
_ICONS = np.frombuffer(zlib.decompress(base64.b85decode(
    'c-qZWTag4I3`9aCAOQ(TKmrnwfCMCr1SB8<2}nS~b;4tq-K*RCxvI;@E<-0Fq&q0}J0tCU2*F!T@0bm_w%%JS$?F%;!~$qqyWEMByEv?toU?e<Xb!Mor$nn^#*1g#ur2&)i7Ug8_VPWGYdF`y9~6?63VFv%='
    '@eRT0xF$b<P2nT?^$y5>KbWGX^A69xrzv0I%IM4jEQ2E5R4E?ZG|2vNep49H?J1jCyEj}*I;mhTOHf6NQr8IB89!tOA|?95eGj}J_X(6OE2`ujQgTX(ukS)tO_(nrdaQ)&Kt1<PNj9DXE$zJ-8ehB6WpCVSl'
    'H;z!olD!?q=|0e|SIGM`1rH=V#S@Q0ynQpOZrBKiQDXbG2{m)0Ki*s|Tm#Sv2T_R!-!Tj%cQ-v*Iqxl%VNHtQlZ3TC<S4h=t4?nkYRkd?;o1!;C1O{a|1aQ0$GOkji>i_L}TSC4xd2vBDkl9AFhzH9m(YZ(d'
    '_U*_r<!v{AB{=-6N%ve&U@J6@l4kkD*W<%JH0T)n|;mwd<bLUw>9my*M)czhYEGDL4Y@D156^Nn;Ch|;Wk#dVx#a@{pNVcOl4OC58<7TRin&bzBSbTpyygE1WUOS922l!MQFrVh35iRI2``@9c?wg)&S`=;0'
    'L*MDSR1eOgS')), np.uint8).reshape(2, 900).astype(np.float32)
_ICONS = _ICONS - _ICONS.mean(1, keepdims=True); _ICONS /= np.linalg.norm(_ICONS, axis=1, keepdims=True)
CTT_KEYS = ((127, 811, 191, 875), (58, 884, 122, 949), (127, 884, 191, 949), (196, 884, 261, 949), (265, 884, 330, 949), (58, 958, 122, 1022), (127, 958, 310, 1022))      # W A S D F shift space


def tools(hud):
    """Is the practice icon there? hud: the 240x90 strip"""
    x = hud[12:42, 30:60].min(axis=2).astype(np.float32).ravel(); x -= x.mean(); n = np.linalg.norm(x)
    return bool(n > 400 and _ICONS[1] @ x / n > .75)


def ctt_keys(f, z=1):
    """Its key display: a key turns all white while it's down, otherwise only its letter is. z: how much smaller the picture is than 1080 high. -> for each of the 7 keys True, False, or None if it isn't there"""
    out = []
    for a, b, c, d in CTT_KEYS:
        t = f[b // z + 1:d // z - 1, a // z + 1:c // z - 1]; t = t.min(axis=2) if t.ndim == 3 else t; m = float(np.median(t)); white = float((t > 185).mean())
        out.append(True if white > .55 or m > 170 and white > .3 else False if m < 100 and white < .35 else None)
    return out


# -- spectating: a dark bar with a name between two arrow buttons, above the bottom middle
ME = []                                # your own names, as they'd be written there
_drawn = {}


_ARROWS = np.frombuffer(zlib.decompress(base64.b85decode(          # the ones next to the name in The Eternal Abyss
    'c-rljE!(Rw42J*0k(H5=k(HH^mB>ltBoc{4A}5i^NhGooi9{lir)68|Sj%2}K7zfkq)DDWMeBbxSn*dxA`qV^ApyE3nI>!!<g%Y9DU(SMWYLYwy3PrRB?#3xVog9S2~}~Q*Jnh^DFVz}v%HXX?hglN1wvNiP'
    'ApTG33wZU0-3jyN0zZG6rg+`6RCa<$`p(!)$u&27oX(DLPSUXf~GdN$4~6+1(_@SLX{Y^FE^V~ibN{ndGEc=6&^ctA>kUdx0uJ#J}4ph7S3|4l>iyhn0hSVkNg_x;US}8FB{j>CdjON?I)$Dtt^-KjY~o<oh'
    '_?ttC<sMQw0jhdvgvwyGU**EX(?T`~fEVgEgsdCh7t%1*Yz#FDA-)yj>*H83(2F(V^A=NfFshPb(erbXh39KbblsTQ&ye!4;qSiXq|{N>F9?tGmu!2A_6k{h6{Rbe5sgC?i)K<)sN7qe6~8D}svMF*=O5$%L'
    'S*VF{qfTA8e!wL9d#PXx4o8X}N$6Y`~8v`1+3rRpBOFAcvRoSoI&!)Xqm+Cf!^58Y5_R)xnsLlMldjSI_5#fqS`4aPO~fEIJR*c~S9jjf)nx!X78OuwQqjS_I~e<TU$>;KE&X`;UY>0C5D')), np.uint8).reshape(2, 37, 37)


def _bar(f, y):
    """Is that bar there, the way Community Top Towers draws it? y: its top on a 1920x1080 picture. f: such a picture"""
    p = f[y:y + 56, 789:1131].astype(np.int16); lo, hi = p.min(2), p.max(2); grey = hi - lo < 26
    mid = grey[6:50, 62:280] & (hi[6:50, 62:280] > 28) & (hi[6:50, 62:280] < 72)          # flat and dark, apart from the name
    if mid[:7].mean() < .85 or mid[-7:].mean() < .85 or mid.mean() < .55: return False
    e = grey & (lo > 125); L, Q = e[2:54, 1:54], e[2:54, 288:341]                        # both buttons have a light edge around a dark inside
    side = lambda b: min(b[:, :6].any(1).mean(), b[:, -6:].any(1).mean(), b[:6].any(0).mean(), b[-6:].any(0).mean())
    return side(L) > .5 and side(Q) > .5 and (hi[8:48, 8:48] < 80).mean() > .7


def _tea_bar(f, y):
    """The same for The Eternal Abyss: see-through, with big white arrows"""
    return all(cv2.matchTemplate(f[y + 8:y + 51, x - 3:x + 40].min(axis=2), a, cv2.TM_CCOEFF_NORMED).max() > .75 for a, x in zip(_ARROWS, (857, 1026)))


def _draw(name, font="name.ttf"):
    """The name in the letters the game uses there"""
    if (name, font) not in _drawn:
        from PIL import Image, ImageDraw, ImageFont
        F = ImageFont.truetype(os.path.join(os.path.dirname(__file__), font), 96); i = Image.new("L", (int(F.getlength(name)) + 40, 150), 0); ImageDraw.Draw(i).text((20, 10), name, font=F, fill=255)
        a = np.array(i); x, y = np.flatnonzero(a.max(0) > 60), np.flatnonzero(a.max(1) > 60); _drawn[name, font] = a[y[0]:y[-1] + 1, x[0]:x[-1] + 1] if len(x) else None
    return _drawn[name, font]


def is_name(t, name, font="name.ttf"):
    """How well a name fits what's written there, 0 to 1. t: the dark part between the buttons, grey"""
    d = _draw(name, font); m = t > (int(t.max()) + float(np.median(t))) / 2; x, y = np.flatnonzero(m.any(0)), np.flatnonzero(m.any(1))
    if d is None or len(x) < 6 or len(y) < 6: return 0.0
    a = t[y[0]:y[-1] + 1, x[0]:x[-1] + 1]; w, h = x[-1] - x[0] + 1, y[-1] - y[0] + 1
    if abs(w / h / (d.shape[1] / d.shape[0]) - 1) > .16: return 0.0
    d = cv2.resize(d, (w, h), interpolation=cv2.INTER_AREA); return float(cv2.matchTemplate(cv2.copyMakeBorder(a, 2, 2, 2, 2, cv2.BORDER_REPLICATE), d, cv2.TM_CCOEFF_NORMED).max())


def spectating(f, both=False):
    """Is the camera on somebody else? False when the bar shows your own name or isn't there. both: look in the second place too (see Layout.hud)"""
    if game() == "ctt":
        for y in (901, 791)[:1 + both]:
            if _bar(f, y): t = f[y + 5:y + 51, 850:1070].min(axis=2); return not any(is_name(t, n) > .8 for n in ME)
        return False
    for y in (861, 701)[:1 + both]:
        if _tea_bar(f, y):
            t = f[y:y + 57, 906:1015].min(axis=2)          # the display name, and under it the username
            return not any(is_name(t[2:29], n, "name-bold.ttf") > .75 or is_name(t[30:56], "@" + n, "name-bold.ttf") > (.6 if len(n) < 15 else .42) for n in ME)
    return False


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
    if (blue > 45).sum() < 200: return False              # "All-jumping" is a much paler blue than "Practicing"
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
            g = slice(o, o + nx + ink.shape[1] - 1); d = cv2.matchTemplate(top[:, g], edge, cv2.TM_CCORR); ok &= (d > 38) & (cv2.matchTemplate(blue[:, g], ink, cv2.TM_CCORR) > 45); tot = tot + d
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


def noclip(f, move=0, n=70, loose=False):
    """Practice mode's toolbar has the tool you're holding inside a thick light blue frame. Noclip is the first of the five.
    -> whether noclip is on"""
    if f.shape[0] != 1080: return False
    c = f.shape[1] // 2 + move; p = f[985:1080, c - 200:c - 60, :3].astype(np.int16); b, g, r = p[..., 0], p[..., 1], p[..., 2]
    m = (b > 215 - 10 * (n < 70)) & (b - r > 70) & (b - g > 60) & (r > 85 - 20 * (n < 70)) & (g > 95)            # the frame is one flat color
    x = 19 + (70 - n) // 2; s = m[90 - n:90, x:x + n]; ring = np.ones((n, n), bool); ring[8:-8, 8:-8] = False; ring[:9, :12] = False; edge = s[ring].mean(); inside = s[14:-14, 14:-14].mean()
    if .3 < edge <= .72 and loose:                     # a resized picture: its edges are softer and can sit a pixel off
        ring[:1] = ring[-1:] = ring[:, :1] = ring[:, -1:] = False; ring[6:-6, 6:-6] = False
        edge = max(m[90 - n + a:90 + a, x + b:x + b + n][ring].mean() for a in (-1, 0, 1) for b in (-1, 0, 1))
    return bool(edge > .72 and inside < .35)


def tool_out(f):
    """Is a tool in the hotbar selected? In a tiered that's a noclip or checkpoint tool. Its slot gets a bright border all the way around. f: 1920x1080"""
    g = f[940:1070, 560:1360].astype(np.int16); b, gr, r = g[..., 0], g[..., 1], g[..., 2]
    m = ((g.min(2) > 215) | (abs(b - 233) < 26) & (abs(gr - 142) < 26) & (abs(r - 90) < 26)).astype(np.uint8)
    if m.sum() < 150: return False
    n, _, S, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    for x, y, w, h, a in S[1:]:
        if 42 <= w <= 100 and abs(w - h) <= 4 and a < .5 * w * h and y > 8:
            p = m[y:y + h, x:x + w]
            if min(p[:5].max(0).mean(), p[-5:].max(0).mean(), p[:, :5].max(1).mean(), p[:, -5:].max(1).mean()) > .85: return True
    return False


def look(frame, layout, plain=False):
    """Everything needed from one picture. A thumbnail is only kept for one in five (about one a second).
    plain: not in one of the towers. The chat is left out there, in a small obby it would be most of what there is to recognize.
    2: it knows which obby this is, so a timer is only looked for at the size it had last"""
    global _looked
    _looked += 1
    if plain == 2: hud = layout.cut(frame, layout.scale); timer = read_timer(hud)
    else: hud, timer = layout(frame)
    w = view1080(frame); v = small_view(w); u = layout.hud(frame); ctt = game() == "ctt"
    if plain and timer is None:
        blue = (_sure if tools(hud) else None) if ctt else blue_text(u); jpg = thumb_small(v) if _looked % 5 == 1 else b""; v[:135, :175] = 0
        return dict(timer=None, watch=False, game=None, strip=None, feat=fingerprint_small(v), go=None, blue=blue, clip=False, tool=tool_out(w), jpg=jpg)
    if ctt:
        k = ctt_keys(u); go = None if None in k[:4] else any(k[:4]) or bool(k[6]); blue = _sure if tools(hud) else None; clip = noclip(u, 37, 67, True)      # its toolbar has one tool less
    else: go, blue, clip = moving(u), blue_text(u), noclip(u, loose=u is not frame)
    return dict(timer=timer, watch=spectating(u, u is not frame), game=game() if timer is not None else None, strip=name_strip(hud), feat=fingerprint_small(v), go=go, blue=blue, clip=clip, jpg=thumb_small(v) if _looked % 5 == 1 else b"")


def read_video(path, progress=lambda f: None, plain=False):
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
                x = look(f, lay, plain)
                if not x["watch"]: out.append(dict(x, t=t))          # not while spectating somebody
        i += 1
        if i % 60 == 0:
            progress(min(1, i / total))
    if not out:
        raise ValueError("No frames could be read from that video.")
    return out
