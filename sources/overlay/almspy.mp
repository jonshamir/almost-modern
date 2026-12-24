% almspy.mp: geometry logger for Computer Modern under MetaPost's mfplain.
% Part of Almost Modern (MIT license). Not a Knuth file.
%
% mfplain fixes pt at 49.8 pixels and makes round, hround, vround and good.*
% identities, so shapes are ideal whatever the mode; mag only scales output.
%
% Load after mfplain and before a CM driver:
%   mpost -mem=mfplain '\relax input almspy; input cmr10'
%
% Instead of drawing, every character's finished picture is walked component
% by component and written to <jobname>.spy, one record per line:
%
%   CHAR code wd ht dp ic w pt ds    (sharp values in pt, w in pixels,
%                                    pt = pixels per point, ds = design size)
%   NAME text                        the cmchar string, if any
%   ITEM kind sign cyclic length     kind: fill | stroke | other
%                                    sign: + (ink) | - (exactly the background colour)
%   PEN n                            n knots of makepath of the pen follow
%   K x y inx iny outx outy          one knot (point, precontrol, postcontrol)
%   CULL                             a cullit or cull call (no-op in mfplain)
%   END
%
% Coordinates are in pixels from the character's reference point, after the
% (xoffset, yoffset) shift that shipit applies. Components are in paint order. In mfplain, unfill/undraw/erase paint in
% the background colour (white), so they show up as sign "-".

string alm_spy_;
alm_spy_ := jobname & ".spy";

def alm_w_ expr s = write s to alm_spy_ enddef;

vardef alm_n_(expr x) = decimal x enddef;

def alm_knots_(expr p) =
  for k = 0 upto (if cycle p: length p - 1 else: length p fi):
    alm_w_ "K " & alm_n_(xpart point k of p) & " " & alm_n_(ypart point k of p)
      & " " & alm_n_(xpart precontrol k of p) & " " & alm_n_(ypart precontrol k of p)
      & " " & alm_n_(xpart postcontrol k of p) & " " & alm_n_(ypart postcontrol k of p);
  endfor
enddef;

% Negative paint is exactly the background colour (unfill, undraw, erase in
% mfplain). Ink is black, or proofcolor in proof modes; never test a single
% channel against a threshold.
vardef alm_is_background_(expr it) =
  (redpart it = redpart background) and (greenpart it = greenpart background)
    and (bluepart it = bluepart background)
enddef;

def alm_log_char_ =
  alm_w_ "CHAR " & alm_n_(charcode) & " " & alm_n_(charwd) & " "
    & alm_n_(charht) & " " & alm_n_(chardp) & " " & alm_n_(charic) & " " & alm_n_(w)
    & " " & alm_n_(pt) & " " & alm_n_(designsize);
  if alm_name_ <> "": alm_w_ "NAME " & alm_name_; fi
  alm_name_ := "";
  % shipit applies (xoffset, yoffset); cmbase's adjust_fit sets xoffset := -l
  for item within (currentpicture shifted (xoffset, yoffset)):
    alm_w_ "ITEM "
      & (if filled item: "fill" elseif stroked item: "stroke" else: "other" fi)
      & (if alm_is_background_(item): " -" else: " +" fi)
      & (if filled item or stroked item:
           (if cycle pathpart item: " 1 " else: " 0 " fi)
           & alm_n_(length pathpart item)
         else: " 0 0" fi);
    if filled item or stroked item:
      alm_knots_(pathpart item);
      begingroup save pp; path pp; pp := makepath penpart item;
      alm_w_ "PEN " & alm_n_(if cycle pp: length pp else: length pp + 1 fi);
      alm_knots_(pp);
      endgroup;
    fi
  endfor
  alm_w_ "END";
enddef;

% Record each character's cmchar string. cmbase binds cmchar to a no-op and
% declares it outer (its iff/lose_it machinery relies on that), so load cmbase
% here, rebind cmchar, and declare it outer again. Drivers skip cmbase once
% it is known.
input cmbase;
string alm_name_; alm_name_ := "";
def alm_cmchar_ expr s = alm_name_ := s enddef;
let cmchar = alm_cmchar_;
outer cmchar;

% Draw with shrink_fit = 0, the ideal-shape value. cmbase sets
% shrink_fit := 1+hround(2letter_fit#*hppp)-2letter_fit (cmbase.mf:594), one
% device pixel, and draws every glyph that much narrower until endchar; under
% mfplain that is one MetaPost pixel, 1/498 em at 10 pt. cmbase's own
% high-resolution modes use 0 (cmbase.mf:595). csc.mf calls font_setup a
% second time, so the wrapper applies on every call. Only drawing changes:
% charwd and the TFM do not depend on shrink_fit.
let alm_font_setup_ = font_setup;
def font_setup = alm_font_setup_; shrink_fit := 0; enddef;

let alm_shipit_ = shipit;
def shipit = alm_log_char_; alm_shipit_ enddef;

def cullit = alm_w_ "CULL" enddef;
def cull text t = alm_w_ "CULL" enddef;
