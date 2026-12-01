"""Innovation-policy vocabulary: decides what counts as in scope, and the topic tags."""
import re

TOPICS = {
    "Venture capital and startup finance": r"venture capital|\bVCs?\b|venture[- ]backed|startup financ|angel invest|seed (stage|funding|round)|limited partners|private equity|private markets|\bIPOs?\b|initial public offering",
    "Entrepreneurship and business dynamism": r"entrepreneur|startups?|start-ups?|new (business|firm)s? (formation|creation|entry)|business (formation|dynamism|applications)|small business(es)?|firm entry|young firms",
    "R&D and science funding": r"\bR&D\b|research and development|basic research|science funding|federal (research|science)|\bNIH\b|\bNSF\b|\bDARPA\b|\bARPA-[EH]\b|research grants?|indirect costs?",
    "Universities and technology transfer": r"technology transfer|tech transfer|university (patent|spin|startup|licens)|academic (entrepreneur|spinoff|spin-off)|Bayh-Dole|lab-to-market|commerciali[sz]ation",
    "Patents and intellectual property": r"patents?|intellectual property|\bPTAB\b|\bUSPTO\b|trade secrets?|copyright",
    "Artificial intelligence": r"artificial intelligence|\bAI\b|machine learning|large language models?|\bLLMs?\b|generative AI|frontier models?",
    "Semiconductors and industrial policy": r"semiconductors?|\bchips?\b|CHIPS (Act|and Science)|industrial policy|reshoring|manufacturing (policy|base|renaissance)|supply chains?",
    "Energy and climate technology": r"clean energy|energy (innovation|technology|transition)|climate tech|decarboni[sz]|nuclear (power|energy|reactor)|fusion|battery|batteries|grid|permitting|Inflation Reduction Act",
    "Defense and national security innovation": r"defen[cs]e (innovation|industrial base|tech|procurement|acquisition)|national security|dual[- ]use|Pentagon|\bDoD\b|Office of Strategic Capital|hypersonic|drones?",
    "Health and biomedical innovation": r"biotech|biopharma|drug (development|pricing|discovery)|pharmaceutical innovation|\bFDA\b|medical devices?|clinical trials?|biomedical",
    "Regional innovation and place-based policy": r"regional (innovation|tech hubs?|economic development)|tech hubs?|place-based|innovation (clusters?|ecosystems?)|left-behind|heartland|rural innovation|opportunity zones?",
    "Talent and high-skilled immigration": r"high[- ]skilled immigra|\bH-?1B\b|\bO-?1\b|green cards?|STEM (workforce|talent|graduates|education)|startup visa|immigrant (entrepreneur|founder|inventor)",
    "Tax policy for investment and innovation": r"R&D (tax )?credit|research (tax )?credit|Section 174|\bQSBS\b|Section 1202|carried interest|capital gains (tax|rate)|tax (incentives?|treatment) (for|of) (investment|innovation|R&D)",
    "Competition and antitrust": r"antitrust|competition policy|market concentration|merger (guidelines|review)|\bFTC\b|killer acquisitions?|big tech",
    "Productivity and growth": r"productivity (growth|slowdown)|total factor productivity|\bTFP\b|economic growth|innovation and growth|diffusion of (technology|innovation)",
    "China and economic security": r"\bChina\b|Chinese|economic security|export controls?|outbound investment|\bCFIUS\b|decoupling|strategic competition",
    "Capital markets and securities regulation": r"\bSEC\b|securities (regulation|law)|accredited investors?|public companies|disclosure (rules|requirements)|Regulation (A|D|CF)|crowdfunding",
}
TOPICS = {k: re.compile(v, re.I) for k, v in TOPICS.items()}

# Core signal: a piece is in scope only if it is about innovation, R&D, entrepreneurship or VC, not merely mentioning AI or China.
CORE = re.compile(r"innovat|entrepreneur|startups?|start-ups?|venture capital|\bR&D\b|research and development|technology transfer|patents?|"
                  r"science (and technology )?policy|industrial policy|business dynamism|new firms?|tech(nology)? (policy|hubs?|commerciali[sz]ation)|"
                  r"basic research|commerciali[sz]ation|semiconductor|productivity growth|\bSBIR\b|\bSTTR\b|ARPA|DARPA|CHIPS (Act|and Science)", re.I)


def topics_of(text, long_text=False):
    need = 3 if long_text else 1
    return [k for k, rx in TOPICS.items() if len(rx.findall(text)) >= need]


def prefilter(title_or_slug):
    """Cheap test before fetching: innovation core terms or any topic term in the title or URL slug."""
    return bool(CORE.search(title_or_slug) or any(rx.search(title_or_slug) for rx in TOPICS.values()))


def in_scope(title, text=""):
    """Title names an innovation theme, or the body returns to them, or it is substantially about two topics."""
    if CORE.search(title or ""):
        return True
    if len(CORE.findall(text or "")) >= 3:
        return True
    return len([k for k, rx in TOPICS.items() if len(rx.findall(text or "")) >= 3]) >= 2
