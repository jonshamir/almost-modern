% cpmspy.mp: geometry logger for Computer Modern under MetaPost's mfplain.
% Part of Computer Postmodern (MIT license). Not a Knuth file.
%
% mfplain fixes pt at 49.8 pixels and makes round, hround, vround and good.*
% identities, so shapes are ideal whatever the mode; mag only scales output.
%
% Load after mfplain and before a CM driver:
%   mpost -mem=mfplain '\relax input cpmspy; input cmr10'
%
% Instead of drawing, every character's finished picture is walked component
% by component and written to <jobname>.spy, one record per line:
%
%   CHAR code wd ht dp ic w pt ds    (sharp values in pt, w in pixels,
%                                    pt = pixels per point, ds = design size)
%   NAME text                        the cmchar string, if any
%   ITEM kind sign cyclic length op ordinal
%                                    kind: fill | stroke | other
%                                    sign: + (ink) | - (exactly the background colour)
%                                    op: the paint macro that added it (see below)
%                                    ordinal: its index in the character's picture
%   PEN n                            n knots of makepath of the pen follow
%   K x y inx iny outx outy          one knot (point, precontrol, postcontrol)
%   CULL                             a cullit or cull call (no-op in mfplain)
%   END
%
% Coordinates are in pixels from the character's reference point, after the
% (xoffset, yoffset) shift that shipit applies. Components are in paint order. In mfplain, unfill/undraw/erase paint in
% the background colour (white), so they show up as sign "-".
%
% op is one of fill filldraw draw unfill undraw unfilldraw erase penstroke
% drawdot undrawdot cutdraw, or also for a component no paint macro added
% (addto ... also). Each paint macro records its name for the component it
% is about to add, at index length currentpicture, unless a macro around it
% already did: the outermost wins (erase fill -> erase, penstroke -> penstroke,
% cutdraw -> cutdraw).

string cpm_spy_;
cpm_spy_ := jobname & ".spy";

def cpm_w_ expr s = write s to cpm_spy_ enddef;

vardef cpm_n_(expr x) = decimal x enddef;

def cpm_knots_(expr p) =
  for k = 0 upto (if cycle p: length p - 1 else: length p fi):
    cpm_w_ "K " & cpm_n_(xpart point k of p) & " " & cpm_n_(ypart point k of p)
      & " " & cpm_n_(xpart precontrol k of p) & " " & cpm_n_(ypart precontrol k of p)
      & " " & cpm_n_(xpart postcontrol k of p) & " " & cpm_n_(ypart postcontrol k of p);
  endfor
enddef;

% Negative paint is exactly the background colour (unfill, undraw, erase in
% mfplain). Ink is black, or proofcolor in proof modes; never test a single
% channel against a threshold.
vardef cpm_is_background_(expr it) =
  (redpart it = redpart background) and (greenpart it = greenpart background)
    and (bluepart it = bluepart background)
enddef;

def cpm_log_char_ =
  cpm_w_ "CHAR " & cpm_n_(charcode) & " " & cpm_n_(charwd) & " "
    & cpm_n_(charht) & " " & cpm_n_(chardp) & " " & cpm_n_(charic) & " " & cpm_n_(w)
    & " " & cpm_n_(pt) & " " & cpm_n_(designsize);
  if cpm_name_ <> "": cpm_w_ "NAME " & cpm_name_; fi
  cpm_name_ := "";
  cpm_ordinal_ := 0;
  % shipit applies (xoffset, yoffset); cmbase's adjust_fit sets xoffset := -l
  for item within (currentpicture shifted (xoffset, yoffset)):
    cpm_w_ "ITEM "
      & (if filled item: "fill" elseif stroked item: "stroke" else: "other" fi)
      & (if cpm_is_background_(item): " -" else: " +" fi)
      & (if filled item or stroked item:
           (if cycle pathpart item: " 1 " else: " 0 " fi)
           & cpm_n_(length pathpart item)
         else: " 0 0" fi)
      & " " & (if known cpm_op_[cpm_ordinal_]: cpm_op_[cpm_ordinal_] else: "also" fi)
      & " " & cpm_n_(cpm_ordinal_);
    cpm_ordinal_ := cpm_ordinal_ + 1;
    if filled item or stroked item:
      cpm_knots_(pathpart item);
      begingroup save pp; path pp; pp := makepath penpart item;
      cpm_w_ "PEN " & cpm_n_(if cycle pp: length pp else: length pp + 1 fi);
      cpm_knots_(pp);
      endgroup;
    fi
  endfor
  cpm_w_ "END";
  string cpm_op_[];  % fresh tags for the next character
enddef;

% Paint-time tags: cpm_op_[k] is the macro that added component k of
% currentpicture. Only an unknown entry is set, so the outermost macro wins.
string cpm_op_[];
numeric cpm_ordinal_;
def cpm_tag_(expr s) =
  if unknown cpm_op_[length currentpicture]: cpm_op_[length currentpicture] := s; fi
enddef;

% Record each character's cmchar string. cmbase binds cmchar to a no-op and
% declares it outer (its iff/lose_it machinery relies on that), so load cmbase
% here, rebind cmchar, and declare it outer again. Drivers skip cmbase once
% it is known.
%
% Draw with shrink_fit = 0, the ideal-shape value. cmbase sets
% shrink_fit := 1+hround(2letter_fit#*hppp)-2letter_fit (cmbase.mf:594), one
% device pixel, and draws every glyph that much narrower until endchar; under
% mfplain that is one MetaPost pixel, 1/498 em at 10 pt. cmbase's own
% high-resolution modes use 0 (cmbase.mf:595). csc.mf calls font_setup a
% second time, so the wrapper applies on every call. Only drawing changes:
% charwd and the TFM do not depend on shrink_fit.
%
% Both hooks are one macro, defined before cmbase makes cmchar outer. An
% overlay run (run_mp sets cpm_overlay_ when the driver inputs cpmbase) loads
% no Knuth base here: the overlay's cpmbase.mf, which its driver loads after
% this file, applies the hooks itself, and Knuth's cmbase.mf is never opened.
string cpm_name_; cpm_name_ := "";
def cpm_cmchar_ expr s = cpm_name_ := s enddef;
def cpm_hook_base_ =
  let cmchar = cpm_cmchar_; outer cmchar;
  let cpm_font_setup_ = font_setup;
  def font_setup = cpm_font_setup_; shrink_fit := 0; enddef;
enddef;
if unknown cpm_overlay_: input cmbase; cpm_hook_base_; fi

% Wrap mfplain's paint macros (mfplain.mp, "macros for drawing and
% filling"): tag first, then paint as mfplain does.
let cpm_fill_ = fill;
def fill expr c = cpm_tag_("fill"); cpm_fill_ c enddef;
let cpm_draw_ = draw;
def draw expr p = cpm_tag_("draw"); cpm_draw_ p enddef;
let cpm_filldraw_ = filldraw;
def filldraw expr c = cpm_tag_("filldraw"); cpm_filldraw_ c enddef;
let cpm_drawdot_ = drawdot;
def drawdot expr z = cpm_tag_("drawdot"); cpm_drawdot_ z enddef;
let cpm_penstroke_ = penstroke;
def penstroke text t = cpm_tag_("penstroke"); cpm_penstroke_ t enddef;
let cpm_cutdraw_ = cutdraw;
def cutdraw text t = cpm_tag_("cutdraw"); cpm_cutdraw_ t enddef;
def unfill expr c = cpm_tag_("unfill"); cpm_fill_ c withcolor background enddef;
def undraw expr p = cpm_tag_("undraw"); cpm_draw_ p withcolor background enddef;
def unfilldraw expr c =
  cpm_tag_("unfilldraw"); cpm_filldraw_ c withcolor background enddef;
def undrawdot expr z =
  cpm_tag_("undrawdot"); cpm_drawdot_ z withcolor background enddef;
def erase text t =
  cpm_tag_("erase");
  def _e_ = withcolor background hide(def _e_=enddef;) enddef;
  t _e_
enddef;

let cpm_shipit_ = shipit;
def shipit = cpm_log_char_; cpm_shipit_ enddef;

def cullit = cpm_w_ "CULL" enddef;
def cull text t = cpm_w_ "CULL" enddef;
