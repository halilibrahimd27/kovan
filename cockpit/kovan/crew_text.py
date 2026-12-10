"""kovan's own boardroom lines in Turkish, for crews created from a Turkish UI.

Applied to kovan's template text only: what you or the roles wrote (goals, notes, ideas, plans) is never rewritten. Split out of crew.py; crew re-exports every name."""
import re


# kovan's own boardroom lines in Turkish, for crews created from a Turkish UI. Applied to template text only;
# what you or the roles wrote (goals, notes, ideas, plans) is never rewritten.
TR_ROLE = {'Frontend developer': 'Ön yüz geliştirici', 'Backend developer': 'Arka yüz geliştirici', 'DevOps engineer': 'DevOps mühendisi',
           'Ideator': 'Fikir üretici', 'Planner': 'Planlayıcı', 'Developer': 'Geliştirici', 'Tester': 'Testçi',
           'Reviewer': 'İnceleyici', 'Finance': 'Finans', 'Advisor': 'Danışman', 'Scout': 'Kâşif'}
OPTION_TR = {'models': 'modeller', 'efforts': 'efor', 'fresh': 'taze oturumlar', 'weekly_pause': 'haftalık sınır', 'budget': 'bütçe',
             'quota_pause': '5 saatlik sınır', 'hours': 'mesai saatleri', 'allow': 'izinli komutlar', 'deny': 'yasak komutlar',
             'web': 'web erişimi', 'idle_command': 'boşta komutu', 'check': 'denetim komutu', 'check_timeout': 'denetim süresi',
             'max_attempts': 'deneme sayısı', 'milestone_approval': 'kilometre taşı onayı', 'policy': 'izinler',
             'push_command': 'push komutu', 'request_command': 'istek komutu', 'auto_next': 'sıradaki hedef', 'trace': 'izleme kaydı', 'commit_trailer': 'commit imzası', 'advisor': 'danışman', 'start_at': 'başlama saati',
             'replan': 'yeniden planlama', 'approver': 'plan onayı', 'context_window': 'bağlam tavanı', 'scout': 'kâşif',
             'scout_model': 'kâşif modeli', 'batch_nudge': 'toplu okuma hatırlatması', 'handoff': 'yapılandırılmış devir', 'lean_tools': 'yalın araçlar',
             'when_needed': 'yalnız gerektiğinde', 'routing': 'model yönlendirme',
             'shares': 'departman payları', 'brain': 'şirket arşivi',
             'plugins': 'eklentiler'}


SPEND_TR = {'searches': 'aramalar', 'printing files': 'dosya yazdırma', 'edits': 'düzenlemeler', 'commands': 'komutlar',
            'subagents': 'alt ajanlar', 'the web': 'web', 'batched requests': 'toplu istekler', 'other tools': 'diğer araçlar'}


def _titled_list(text, rx, fmt):
    """Translate the role titles in a "Title …, Title …" list; ``fmt`` rebuilds a part from the title and the match."""
    out = []
    for part in text.split(', '):
        x = re.match(rx, part)
        out.append(fmt(TR_ROLE.get(x.group(1), x.group(1)), x) if x else part)
    return ', '.join(out)


def _closing(m):
    text = 'Kapanış muhasebesi: %s kilometre taşından %s tamam, %s rol turu' % (m.group(2), m.group(1), m.group(3))
    if m.group(4):
        text += ', haftalık limitten %s puan' % m.group(4)
    text += '. Departmanlara göre: %s.' % _titled_list(m.group(5), r'^(.+?) (\d+)%(.*)$',
                                                      lambda t, x: '%s %%%s%s' % (t, x.group(2), x.group(3)))
    if m.group(6):
        text += ' Payını aşanlar: %s.' % _titled_list(m.group(6), r'^(.+?) \((\d+)%\)$',
                                                     lambda t, x: '%s (pay %%%s)' % (t, x.group(2)))
    if m.group(7):
        text += ' Yeniden gönderilen bağlamın en büyük payı: %s (%%%s).' % (SPEND_TR.get(m.group(7), m.group(7)), m.group(8))
    if m.group(9):
        text += ' Codex’te (OpenAI planın): %s.' % _titled_list(m.group(9), r'^(.+?) (\S+) output tokens$',
                                                               lambda t, x: '%s %s çıktı jetonu' % (t, x.group(2)))
    return text


def _role(m, group=1):
    return TR_ROLE.get(m.group(group), m.group(group))


TR_LINES = [
    (r'^Suggest projects: (.*)\.$', r'Proje öner: \1.'), (r'^Suggest projects\.$', 'Proje öner.'),
    (r'^Crew created in (.+)\. The Ideator goes first\.$', r'Ekip \1 içinde kuruldu. Önce Fikir üretici başlıyor.'),
    (r'^Crew created in (.+)\. The Planner goes first\.$', r'Ekip \1 içinde kuruldu. Önce Planlayıcı başlıyor.'),
    (r'^Plan approved — go ahead\.$', 'Plan onaylandı — başlayın.'), (r'^Please revise the plan: ', 'Lütfen planı düzelt: '),
    (r'^Let’s build “(.+)”\.$', r'“\1” yapılsın.'), (r'^More ideas, please\.', 'Başka fikirler lütfen.'),
    (r'^Continue with the next milestone\.$', 'Sonraki kilometre taşıyla devam edin.'), (r'^Try again\.', 'Yeniden deneyin.'),
    (r'^Skip “(.+)”\.$', r'“\1” geçilsin.'), (r'^Pause\.$', 'Duraklat.'), (r'^Resume\.$', 'Sürdür.'), (r'^Stop the crew\.$', 'Ekibi durdur.'),
    (r'^(.+?) session resumed\.$', lambda m: _role(m) + ' oturumu yeniden açıldı.'),
    (r'^(.+?) joined \(a new Claude Code session\)\.$', lambda m: _role(m) + ' katıldı (yeni bir Claude Code oturumu).'),
    (r'^(.+?) joined \(a new Codex session(?:, (.+?))?\)\.$',
     lambda m: _role(m) + ' katıldı (yeni bir Codex oturumu%s).' % (', ' + m.group(2) if m.group(2) else '')),
    (r'^Pausing: the 5-hour usage window is at (\d+)% \(limit (\d+)%\)\.', r'Duraklıyorum: 5 saatlik kullanım penceresi %\1 (sınır %\2).'),
    (r'^Pausing: the 7-day usage window is at (\d+)% \(limit (\d+)%\)\.', r'Duraklıyorum: haftalık kullanım penceresi %\1 (sınır %\2).'),
    (r' I will resume at ([\d.: ]+)\.$', r' Devam saati: \1.'),
    (r'^Outside working hours \((\S+)–(\S+)\) — the crew rests until ([\d.: ]+)\.$', r'Mesai dışı (\1–\2) — ekip dinleniyor; devam saati: \3.'),
    (r'^Working hours — resuming\.$', 'Mesai başladı — devam ediliyor.'),
    (r'^The crew starts at ([\d.: ]+)\.$', r'Ekibin başlama saati: \1.'),
    (r'^Start time — the crew begins\.$', 'Başlama saati geldi — ekip başlıyor.'),
    (r'^Ran `(.+)` \(exit (\d+)\)\.$', r'`\1` çalıştırıldı (çıkış kodu \2).'),
    (r'^Kept the uncommitted work in `(.+)`\.$', r'Commit edilmemiş iş `\1` altında saklandı.'),
    (r'^Pushed (\S+), but the request command failed \((.*)\)\. Open the (merge|pull) request: ',
     lambda m: '%s push edildi ama istek komutu başarısız oldu (%s). %s isteğini aç: ' % (m.group(1), m.group(2),
                                                                                       'Merge' if m.group(3) == 'merge' else 'Pull')),
    (r'^The advisor’s next goal could not start: (.*) — give the next goal yourself\.$', r'Danışmanın seçtiği hedef başlatılamadı: \1 — sıradaki hedefi sen ver.'),
    (r'^The advisor leaves the next goal to you: ', 'Danışman sıradaki hedefi sana bırakıyor: '),
    (r'^The advisor could not pick the next goal: ', 'Danışman sıradaki hedefi seçemedi: '),
    (r'^(\d+) note\(s\) for a replaced milestone now wait for “(.+)”\.$', r'Değiştirilen taşın \1 notu artık “\2” taşını bekliyor.'),
    (r'^Note withdrawn before it was delivered: “(.*)”$', r'Not iletilmeden geri çekildi: “\1”'),
    (r'^(.+) saw (\d+)% of the changed production lines \((\d+) of (\d+) files\)(?:, (\d+)% of the test lines)?\.$',
     lambda m: 'Kapsama — %s: değişen üretim satırları %%%s (%s/%s dosya)%s.' % (
         TR_ROLE.get(m.group(1), m.group(1)), m.group(2), m.group(3), m.group(4),
         ', test satırları %%%s' % m.group(5) if m.group(5) else '')),
    (r'^Settings changed: (.*)\.$', lambda m: 'Ayarlar değişti: %s.' % ', '.join(OPTION_TR.get(k, k) for k in m.group(1).split(', '))),
    (r'^Asking (.+) to review the plan before you approve it\.$', r'Planı onaylamadan önce \1 gözden geçiriyor.'),
    (r'^The advisor could not review the plan: ', 'Danışman planı gözden geçiremedi: '),
    (r'^(.+?) sits this one out: the change touches documentation only \((.+)\)\.$',
     lambda m: _role(m) + ' bu taşı atlıyor: değişiklik yalnız belgelere dokunuyor (%s).' % m.group(2)),
    (r'^Routing: a (small|normal|large) milestone — roles without a model of their own use (\S+)\.$',
     lambda m: 'Model yönlendirme: %s bir taş — kendi modeli seçilmemiş roller %s kullanıyor.' % (
         {'small': 'küçük', 'normal': 'normal', 'large': 'büyük'}[m.group(1)], m.group(2))),
    (r'^Routing: the attempt failed on the smaller model; (.+) start again on the default model\.$',
     lambda m: 'Model yönlendirme: deneme küçük modelde geçmedi; %s varsayılan modelle yeniden başlıyor.' % ', '.join(
         TR_ROLE.get(x, x) for x in m.group(1).split(', '))),
    (r'^New milestone, fresh sessions: (.+)\.$', lambda m: 'Yeni kilometre taşı, yeni oturumlar: %s.' % ', '.join(
        TR_ROLE.get(x, x) for x in m.group(1).split(', '))),
    (r'^New goal, fresh sessions: (.+)\.$', lambda m: 'Yeni hedef, yeni oturumlar: %s.' % ', '.join(
        TR_ROLE.get(x, x) for x in m.group(1).split(', '))),
    (r'^Pushed (\S+)\. Open the merge request when you are ready: ', r'\1 push edildi. Hazır olduğunda merge request’i aç: '),
    (r'^Pushed (\S+)\. Open the pull request when you are ready: ', r'\1 push edildi. Hazır olduğunda pull request’i aç: '),
    (r'^Pushed (\S+) \((\w+)\)\.$', r'\1 push edildi (\2).'),
    (r'^Working on the branch (\S+) \(from (\S+)\)\.$', r'\1 dalında çalışılıyor (\2 dalından açıldı).'),
    (r'^Clean milestone — on to the next one without a replan\.$', 'Temiz geçti — yeniden planlamaya gerek yok, sıradaki taşa geçiliyor.'),
    (r'^The advisor approved the plan — the crew begins\.$', 'Danışman planı onayladı — ekip başlıyor.'),
    (r'^The advisor asks for changes; the Planner revises the plan \(round (\d+) of (\d+)\)\.$',
     r'Danışman değişiklik istiyor; Planlayıcı planı düzeltiyor (tur \1/\2).'),
    (r'^The advisor still asks for changes after (\d+) rounds — the plan waits for you\.$',
     r'Danışman \1 turdan sonra hâlâ değişiklik istiyor — plan senin onayını bekliyor.'),
    (r'^The advisor gave no clear verdict — the plan waits for you\.$', 'Danışman açık bir karar vermedi — plan senin onayını bekliyor.'),
    (r'^Asking (.+) about the blocker before it comes to you \((\d+) of (\d+)\)\.$',
     r'Takılma önce \1’a soruluyor; gerekirse sana düşer (\2/\3).'),
    (r'^The advisor decided: try again\.$', 'Danışman karar verdi: yeniden denensin.'),
    (r'^The advisor leaves the blocker to you: ', 'Danışman takılmayı sana bırakıyor: '),
    (r'^The advisor could not look at the blocker: ', 'Danışman takılmaya bakamadı: '),
    (r'^The advisor gave no clear decision — the blocker waits for you\.$', 'Danışman açık bir karar vermedi — takılma senin kararını bekliyor.'),
    (r'^(\d+) role turns so far', r'Şu ana kadar \1 rol turu'), (r'; 5-hour usage (\d+)%', r'; 5 saatlik kullanım %\1'),
    (r'; 7-day usage (\d+)%', r'; 7 günlük kullanım %\1'),
    (r'; this milestone about (\d+)% of a 5-hour window', r'; bu taş 5 saatlik pencerenin yaklaşık %\1 kadarını kullandı'),
    (r'; (\d+) requests with tools, (\d+)% of them only reads', r'; araçlı \1 istek, yalnız okuma: %\2'),
    (r'; (\d+)% of the resent context went to searches', r'; yeniden gönderilen bağlamın %\1 kadarı aramalara gitti'),
    (r'; (\d+)% of the resent context went to printing files', r'; yeniden gönderilen bağlamın %\1 kadarı dosya yazdırmaya gitti'),
    (r'; (\d+)% of the resent context went to edits', r'; yeniden gönderilen bağlamın %\1 kadarı düzenlemelere gitti'),
    (r'; (\d+)% of the resent context went to commands', r'; yeniden gönderilen bağlamın %\1 kadarı komutlara gitti'),
    (r'; (\d+)% of the resent context went to subagents', r'; yeniden gönderilen bağlamın %\1 kadarı alt ajanlara gitti'),
    (r'; (\d+)% of the resent context went to the web', r'; yeniden gönderilen bağlamın %\1 kadarı web’e gitti'),
    (r'; (\d+)% of the resent context went to batched requests', r'; yeniden gönderilen bağlamın %\1 kadarı toplu isteklere gitti'),
    (r'; (\d+)% of the resent context went to other tools', r'; yeniden gönderilen bağlamın %\1 kadarı diğer araçlara gitti'),
    (r'^The scout reads the project and prepares the Developer’s brief\.$', 'Kâşif projeyi okuyup Geliştirici için taş özetini hazırlıyor.'),
    (r'^The scout could not prepare a brief \((.*)\); the Developer reads the project itself\.$',
     r'Kâşif özet hazırlayamadı (\1); Geliştirici projeyi kendisi okuyacak.'),
    (r'^(.+?) stops at the end of the working hours and continues where it stopped at the next start\.$',
     lambda m: _role(m) + ' mesai bitince turun ortasında durdu; bir sonraki mesai başında kaldığı yerden sürecek.'),
    (r'^(.+?) stops mid-turn and continues where it stopped after the pause\.$',
     lambda m: _role(m) + ' turun ortasında duruyor; duraklama bitince kaldığı yerden sürecek.'),
    (r'^The account hit a usage limit \((.*)\)\. Pausing until (.+?); then (.+?) continues where it stopped\.$',
     lambda m: 'Hesap kullanım sınırına ulaştı (%s). Ekip duraklıyor (devam: %s); sonra %s kaldığı yerden sürecek.' % (
         m.group(1), m.group(2), TR_ROLE.get(m.group(3), m.group(3)))),
    (r'^Blocked: (.*) — retry, skip or stop when you are ready\.$', lambda m: 'Takıldı: ' + localize_reason(m.group(1)) +
     ' — hazır olduğunda yeniden dene, geç ya da durdur.'),
    (r'^Usage window reset — resuming\.$', 'Kullanım penceresi sıfırlandı — devam ediliyor.'),
    (r'^Budget reached: this goal has used (\d+) points of the weekly limit \(budget (\d+)\)\. Raise the budget, or resume for another (\d+) points\.$',
     r'Bütçe doldu: bu hedef haftalık limitten \1 puan kullandı (bütçe \2). Bütçeyi artır ya da sürdür: \3 puan daha açılır.'),
    (r'^Department budget reached: the (.+?) has used about ([\d.]+) points of the weekly limit; its share is (\d+)% of the '
     r'(\d+)-point budget \(([\d.]+) points\)\. Raise its share or the budget, or resume to give it another share\.$',
     lambda m: 'Departman bütçesi doldu: %s haftalık limitten yaklaşık %s puan kullandı; payı %d puanlık bütçenin %%%s kadarı '
               '(%s puan). Payını ya da bütçeyi artır, ya da sürdür: bir pay daha açılır.' % (
                   _role(m), m.group(2), int(m.group(4)), m.group(3), m.group(5))),
    (r'^Closing accounts: (\d+) of (\d+) milestones done, (\d+) role turns(?:, (\d+) points of the weekly limit)?\. '
     r'By department: (.+?)\.(?= Over their share| Largest share| On Codex|$)(?: Over their share: (.+?)\.(?= Largest share| On Codex|$))?'
     r'(?: Largest share of the resent context: (.+?) \((\d+)%\)\.)?(?: On Codex \(your OpenAI plan\): (.+?)\.)?$',
     lambda m: _closing(m)),
    (r'^Needs your OK: ', 'Onayını bekliyor: '),
    (r'^Pick an idea to build, or ask for more\.$', 'İnşa edilecek bir fikir seç ya da başka fikir iste.'),
    (r'^The Planner proposed `(.+)` as the check command\. It is not on the safe list, so kovan will not run it '
     r'unreviewed; set a check command on the crew to enable the CI gate\.$',
     r'Planlayıcı denetim komutu olarak `\1` önerdi. Güvenli listede olmadığı için kovan onu incelenmeden çalıştırmaz; '
     r'CI kapısını açmak için ekibe bir denetim komutu ayarla.'),
    (r'^Waiting for your approval of the plan\. Check command after every milestone: `(.+)`\.$',
     r'Planın onayını bekliyorum. Her kilometre taşından sonra denetim komutu: `\1`.'),
    (r'^Waiting for your approval of the plan\. No check command: only the Reviewer gates each milestone\.$',
     'Planın onayını bekliyorum. Denetim komutu yok: her kilometre taşını yalnız İnceleyici denetler.'),
    (r'^All milestones are done\.$', 'Bütün kilometre taşları tamamlandı.'),
    (r'^Milestone (\d+)/(\d+): ', r'Kilometre taşı \1/\2: '),
    (r'^Escalating: “(.+)” did not pass after (\d+) attempts\. Retry \(optionally with a hint\), skip it, or stop\.$',
     r'Sana taşıyorum: “\1” \2 denemede geçmedi. Yeniden dene (istersen bir ipucuyla), geç ya da durdur.'),
    (r'^Back to the Developer \(attempt (\d+)/(\d+)\)\.$', r'Geliştiriciye geri (deneme \1/\2).'),
    (r'^Back to the (.+?) \(attempt (\d+)/(\d+)\)\.$', lambda m: 'Geri gönderildi: %s (deneme %s/%s).' % (
        _role(m), m.group(2), m.group(3))),
    (r'^I am blocked: ', 'Takıldım: '), (r'(?m)^Files: ', 'Dosyalar: '), (r'^Done\.$', 'Tamam.'),
    (r'(?m)^Evidence: (\d+)/(\d+) criteria$', r'Kanıt: \1/\2 ölçüt'), (r'(?m)^Ran: ', 'Çalıştırılan: '),
    (r'` → exit (\d+|\?)', r'` → çıkış \1'), (r'(?m)^Not verified: ', 'Doğrulanmayan: '),
    (r'(?m)^Added: ', 'Eklenen testler: '), (r'(?m)^Not run: ', 'Çalıştırılmayan: '),
    (r'^Tests fail: ', 'Testler başarısız: '), (r'^Tests pass\. ?', 'Testler geçti. '),
    (r'^Check failed \(`(.+)`, exit (\d+)\):', r'Denetim başarısız (`\1`, çıkış kodu \2):'),
    (r'^Check passed \(`(.+)`, (\d+)s\)\.$', r'Denetim geçti (`\1`, \2 sn).'),
    (r'^Running the security scans \(`(.+)`\)\.$', r'Güvenlik taramaları çalışıyor (`\1`).'),
    (r'^Security scans finished \(exit (\d+), (\d+)s\): ', r'Güvenlik taramaları bitti (çıkış kodu \1, \2 sn): '),
    (r'^Kept out of the commit \(they look like secrets\): ', 'Commit dışında bırakıldı (sır gibi görünüyorlar): '),
    (r'^Changes requested\. ?', 'Değişiklik istendi. '), (r'^Approved\. ?', 'Onaylandı. '),
    (r'^“(.+)” is done', r'“\1” tamamlandı'), (r' — committed (\w+)', r' — commit: \1'), (r' and pushed\.$', ' ve push edildi.'),
    (r' \(nothing to commit\)', ' (commit’lenecek değişiklik yok)'), (r' \(push failed: ', ' (push başarısız: '),
    (r' \(commit failed: ', ' (commit başarısız: '),
    (r'^(\d+) milestones in a row could not be pushed \((.*)\)\. The commits are safe in the local branch (\S+); kovan '
     r'tries again when the crew pauses and when a shift starts\.$',
     r'\1 taş üst üste push edilemedi (\2). Commit’ler yerel \3 dalında güvende; kovan ekip duraklayınca ve vardiya '
     r'başlarken yeniden dener.'),
    (r'^Pushed (\S+) — the commits of (\d+) milestone\(s\) that had not reached the server are there now\.$',
     r'\1 push edildi — sunucuya ulaşmamış \2 taşın commit’leri artık orada.'),
    (r'^Push retried \((.+?)\) and failed again: ', r'Push yeniden denendi (\1), yine başarısız: '),
    (r'^at the start of the shift$', 'vardiya başında'), (r'^as the crew pauses$', 'ekip duraklarken'),
    (r'^commits are not reaching the server$', 'commit’ler sunucuya ulaşmıyor'),
    (r'^Preflight: the (.+?) cannot run — (.+)\. It will fail until this is fixed; `kovan --doctor` shows the details\.$',
     lambda m: 'Ön denetim: %s çalışamıyor — %s. Bu düzeltilene dek başarısız olacak; ayrıntılar için `kovan --doctor`.' % (
         PREFLIGHT_TR.get(m.group(1), m.group(1)), localize_preflight(m.group(2)))),
    (r'^a configured command cannot run$', 'ayarlı bir komut çalışamıyor'),
    (r'^Continue — ', 'Devam — '), (r'^Amend — ', 'Düzelt — '), (r'^Split — ', 'Böl — '), (r'^Escalate — ', 'Sana taşı — '),
    (r' — no reason given$', ' — gerekçe verilmedi'),
    (r'^Milestone finished — waiting for you before the next one\.$', 'Kilometre taşı bitti — sonrakinden önce seni bekliyorum.'),
    (r'^Commit blocked — (\d+) finding\(s\) at ([a-z ]+?) severity\. ?',
     lambda m: 'Commit durduruldu — %s düzeyinde %s bulgu. ' % (' ya da '.join(SEVERITY_TR.get(x, x) for x in m.group(2).split(' or ')), m.group(1))),
    (r'^No blocking findings\. ?', 'Engelleyici bulgu yok. '), (r'^Problems: ', 'Sorunlar: '),
    (r'^Committed (\w+) and pushed — waiting for the CI\.$', r'\1 commit’lendi ve push edildi — CI bekleniyor.'),
    (r'^CI passed on (\w+) ', r'CI geçti (\1) '), (r'^CI failed on (\w+) ', r'CI başarısız (\1) '),
    (r'^Opened a draft pull request: ', 'Taslak pull request açıldı: '), (r'^Opened a pull request: ', 'Pull request açıldı: '),
    (r'^Opened a merge request: ', 'Merge request açıldı: '), (r'^Could not open the (pull|merge) request: ', r'\1 request açılamadı: '),
    (r'^Pushed (\S+)\. Open the merge request in GitLab\.$', r'\1 push edildi. Merge request’i GitLab’de aç.'),
    (r'^Pushed (\S+)\. Open the pull request in GitHub\.$', r'\1 push edildi. Pull request’i GitHub’da aç.'),
    (r'^Files changed after the review; running the check and the review again\.$',
     'İncelemeden sonra dosyalar değişti; denetim ve inceleme yeniden çalışıyor.'),
]
TR_LINES = [(re.compile(p), r) for p, r in TR_LINES]
TR_REASONS = [(re.compile(p), r) for p, r in [
    (r'^pick an idea$', 'bir fikir seç'), (r'^approve the plan$', 'planı onayla'),
    (r'^continue to the next milestone$', 'sonraki kilometre taşına geç'), (r'^paused by you$', 'senin tarafından duraklatıldı'),
    (r'^usage limit$', 'kullanım sınırı'), (r'^budget reached$', 'bütçe doldu'), (r'^department budget reached$', 'departman bütçesi doldu'), (r'^stopped by you$', 'senin tarafından durduruldu'),
    (r'^outside working hours$', 'mesai dışı'), (r'^scheduled start$', 'zamanlı başlangıç'),
    (r'^the advisor is reading the plan$', 'danışman planı okuyor'),
    (r'^the repository has uncommitted changes — commit or stash them, then retry$',
     'depoda commit’lenmemiş değişiklik var — commit’le ya da kenara al, sonra yeniden dene'),
    (r'^the branch (\S+) already exists — choose another name$', r'\1 dalı zaten var — başka bir ad seç'),
    (r'^“(.+)” failed (\d+) times$', r'“\1” \2 kez başarısız oldu'),
    (r'^Planner asks: ', 'Planlayıcı soruyor: '),
    (r'^Codex is not logged in: run `codex login` in a terminal, then retry$',
     'Codex’e giriş yapılmamış: bir terminalde `codex login` çalıştır, sonra yeniden dene'),
    (r'^the Codex CLI is not installed \(brew install --cask codex, then codex login\)$',
     'Codex CLI kurulu değil (brew install --cask codex, sonra codex login)'),
    (r'^internal error: ', 'iç hata: '), (r'^(check|diff|commit) failed: ', r'\1 adımı başarısız: '),
    (r'^(.+?) did not return the JSON it was asked for$', lambda m: _role(m) + ' istenen JSON’u döndürmedi'),
    (r'^(.+?) has been working for over (\d+) hours$', lambda m: _role(m) + ' ' + m.group(2) + ' saatten uzun süredir çalışıyor'),
    (r'^files keep changing after the review$', 'inceleme sonrasında dosyalar değişmeye devam ediyor'),
    (r'^CI: no CI result appeared for (\w+) within (\d+) minutes$', r'CI: \1 için \2 dakikada hiçbir CI sonucu gelmedi'),
    (r'^CI: the CI did not finish within (\d+) minutes$', r'CI: CI \1 dakikada bitmedi'),
    (r'^push failed: ', 'push başarısız: '),
    (r'^(.+?) needs you: ', lambda m: ({'Developer': 'Geliştirici'}.get(m.group(1), m.group(1))) + ' seni bekliyor: '),
    (r'^the Ideator returned no ideas$', 'Fikir üretici hiç fikir döndürmedi'),
    (r'^the Planner returned no milestones$', 'Planlayıcı hiç kilometre taşı döndürmedi'),
]]


PREFLIGHT_TR = {'check command': 'denetim komutu', 'push command': 'push komutu', 'request command': 'istek komutu',
                'scan command': 'tarama komutu', 'idle command': 'boşta komutu', 'CI status command': 'CI durum komutu'}
PREFLIGHT_REASONS = [(re.compile(p), r) for p, r in [
    (r'^`(.+)` is not on kovan’s PATH$', r'`\1` kovan’ın PATH’inde yok'),
    (r'^`(.+)` does not exist or is not executable$', r'`\1` yok ya da çalıştırılabilir değil'),
    (r'^the interpreter `(.+)` of `(.+)` is not on kovan’s PATH$', r'`\2` betiğinin yorumlayıcısı `\1` kovan’ın PATH’inde yok'),
    (r'^the interpreter `(.+)` of `(.+)` does not exist$', r'`\2` betiğinin yorumlayıcısı `\1` yok'),
    (r'^the command cannot be parsed \(an unbalanced quote\?\)$', 'komut ayrıştırılamıyor (kapanmamış bir tırnak mı?)'),
]]


def localize_preflight(text):
    for rx, r in PREFLIGHT_REASONS:
        text = rx.sub(r, text)
    return text


def localize_reason(text):
    for rx, r in TR_REASONS:
        text = rx.sub(r, text)
    return text


def localize(crew, text, reason=False):
    if not text or (crew.get('options') or {}).get('lang') != 'tr':
        return text
    if reason:
        return localize_reason(text)
    for rx, r in TR_LINES:
        text = rx.sub(r, text)
    return text


SEVERITY_TR = {'critical': 'kritik', 'high': 'yüksek', 'medium': 'orta', 'low': 'düşük'}
