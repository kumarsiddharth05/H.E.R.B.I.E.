export type Art = 'doom' | 'doom-screen' | 'doom-emperor' | 'latveria' | 'reed' | 'surfer' | 'venom' | 'wanda' | 'wanda-film'
export type Topic = 'doom' | 'latveria' | 'reed' | 'reed-profile' | 'secret' | 'beyonders' | 'tribunal' | 'venom' | 'multiverse' | 'compare' | 'surfer' | 'wanda' | 'doom-film' | 'venom-film' | 'greeting' | 'unknown'
export const sources: { title: string; info: string; excerpt: string; url: string; art?: Art }[] = [
  { title: 'Doctor Doom in Comics', info: 'Marvel character profile · Earth-616', excerpt: 'Marvel’s character profile recounts Victor von Doom’s early life, the accident that set him against Reed Richards, and his rise to power in Latveria.', url: 'https://www.marvel.com/characters/doctor-doom-victor-von-doom/in-comics', art: 'doom' as Art },
  { title: 'Mister Fantastic in Comics', info: 'Marvel character profile · Earth-616', excerpt: 'The profile traces Reed Richards’ life as a scientist, his rivalry with Victor von Doom, and his role in the Fantastic Four.', url: 'https://www.marvel.com/characters/mister-fantastic-reed-richards/in-comics', art: 'reed' as Art },
  { title: 'Venom in Comics', info: 'Marvel character profile · Earth-616', excerpt: 'Marvel describes Eddie Brock’s bond with the symbiote after it separates from Peter Parker, and their transformation into Venom.', url: 'https://www.marvel.com/characters/venom-eddie-brock/in-comics', art: 'venom' as Art },
  { title: 'Doctor Strange in the Multiverse of Madness', info: 'Marvel Studios · 2022 film', excerpt: 'Marvel’s official synopsis follows Doctor Strange into alternate realities, where he encounters both familiar and unfamiliar allies.', url: 'https://www.marvel.com/movies/doctor-strange-in-the-multiverse-of-madness', art: 'wanda-film' as Art },
  { title: 'Secret Wars (2015)', info: 'Marvel Comics · Limited series, 2015–2016', excerpt: 'After the final incursion, fragments of different realities survive on Battleworld, ruled by God Emperor Doom. The series follows the survivors who challenge that order.', url: 'https://www.marvel.com/comics/series/19619/secret_wars_2015_-_2016' },
  { title: 'Silver Surfer in Comics', info: 'Marvel character profile · Earth-616', excerpt: 'Norrin Radd agrees to become Galactus’s herald to spare Zenn-La. His encounters on Earth eventually lead him to defy Galactus.', url: 'https://www.marvel.com/characters/silver-surfer/in-comics', art: 'surfer' as Art },
  { title: 'Scarlet Witch in Comics', info: 'Marvel character profile · Earth-616', excerpt: 'Marvel’s profile follows Wanda Maximoff through her changing history and her mastery of chaos magic.', url: 'https://www.marvel.com/characters/scarlet-witch-wanda-maximoff/in-comics', art: 'wanda' as Art },
]
export const images: Record<Art, { title: string; caption: string; source?: number }> = {
  doom: { title: 'Doctor Doom', caption: 'Victor von Doom · Original prototype illustration', source: 0 },
  'doom-screen': { title: 'Doom on screen', caption: 'Screen adaptation · Interpretive illustration' },
  'doom-emperor': { title: 'God Emperor Doom', caption: 'Battleworld · Interpretive illustration', source: 4 },
  latveria: { title: 'Overlooking Latveria', caption: 'Castle Doom above Latveria · Original prototype illustration', source: 0 },
  reed: { title: 'Reed Richards', caption: 'Mister Fantastic · Original prototype illustration', source: 1 },
  surfer: { title: 'Silver Surfer', caption: 'Norrin Radd · Original prototype illustration', source: 5 },
  venom: { title: 'Venom', caption: 'Eddie Brock and the symbiote · Original prototype illustration', source: 2 },
  wanda: { title: 'Scarlet Witch in the comics', caption: 'Wanda Maximoff · Comics-inspired illustration', source: 6 },
  'wanda-film': { title: 'Scarlet Witch on screen', caption: 'Wanda Maximoff · Film-inspired illustration', source: 3 },
}
export const featured = [
  { name: 'Doctor Doom', art: 'doom', topic: 'doom', prompt: "Let's go into the rabbit hole of Doctor Doom." },
  { name: 'Silver Surfer', art: 'surfer', topic: 'surfer', prompt: 'Why did the Silver Surfer turn against Galactus?' },
  { name: 'Venom', art: 'venom', topic: 'venom', prompt: 'How did Venom become an antihero?' },
  { name: 'Scarlet Witch', art: 'wanda', topic: 'wanda', prompt: 'How is Scarlet Witch different in the comics and on screen?' },
] as const
export const trail: { name: string; topic: Topic; question: string; seed?: number }[] = [
  { name: 'Doctor Doom', topic: 'doom', question: featured[0].prompt, seed: 11 },
  { name: 'Reed Richards', topic: 'reed-profile', question: 'What makes Reed Richards such an effective foil for Doom?', seed: 13 },
  { name: 'Secret Wars', topic: 'secret', question: 'How does Secret Wars put Doom and Reed’s rivalry to the test?' },
  { name: 'The Beyonders', topic: 'beyonders', question: 'Who are the Beyonders in Secret Wars?' },
  { name: 'The Living Tribunal', topic: 'tribunal', question: 'What is the Living Tribunal’s role in Marvel’s multiverse?' },
]
type Paragraph = { text: string; cite?: number; heading?: string; quote?: boolean; art?: Art[]; panel?: boolean }
export type Reply = { title?: string; intro: string; cite?: number; portrait?: Art; body?: Paragraph[]; dossier?: boolean; trail?: boolean; more?: string }
export const replies: Record<Topic, Reply> = {
  doom: {
    title: 'Doctor Doom, behind the mask',
    intro: 'The most interesting thing about Victor von Doom isn’t that he wants to rule the world. It’s that he sincerely believes the world would be safer if he did. That conviction makes him more interesting than a tyrant in armor—and much harder to argue with.',
    portrait: 'doom',
    body: [
      { text: 'Start with the main Marvel Comics continuity. Victor grows up in a persecuted Romani community in Latveria. His mother, Cynthia, is a sorceress whose fate helps explain why he never sees a hard boundary between magic and science. As a young man, he builds a machine to reach beyond death itself. Reed Richards warns him about a flaw in the calculations. Victor proceeds anyway.', cite: 0 },
      { heading: 'The wound he won’t name', text: 'The machine explodes. The degree of physical damage has varied by telling, but the bigger wound is remarkably consistent: someone else saw the mistake before Victor did. Blaming Reed turns an admission of fallibility into a grievance that Victor can keep alive for decades.' },
      { text: 'The mask doesn’t just hide a scar. It lets Victor decide what the rest of the world gets to see.', quote: true },
      { heading: 'A country as a promise', text: 'Latveria is where that impulse becomes political. Doom doesn’t treat it as a disposable conquest. It’s his home, and his rule is often written as a source of stability as well as fear. But he asks his people to accept a bargain they cannot meaningfully refuse: he will keep them safe, and he alone will define what safety means.', cite: 0, art: ['latveria'], panel: true },
      { heading: 'Why Reed matters', text: 'Both men can imagine solutions no one else can. Reed, at his best, builds with people whose judgment can challenge his own. Doom tends to make cooperation conditional on submission. Secret Wars makes the difference tangible: Doom keeps a broken world alive, but makes its survival inseparable from his right to rule it.', cite: 4 },
      { text: 'That’s why the question “Is Doom good or evil?” gets less interesting the longer you sit with him. A better one is whether he can imagine being responsible for people without owning their choices.' },
    ],
    dossier: true, trail: true,
    more: 'A good next step is to ask what Latverians get from Doom’s protection—and what they give up in exchange.',
  },
  latveria: {
    title: 'Protection isn’t the same as freedom',
    intro: 'Yes, I think he genuinely cares. The harder question is what his care permits other people to want. To Doom, protecting Latveria and being obeyed by Latveria are so deeply intertwined that he rarely sees a need to separate them.',
    body: [
      { text: 'Remember that it is the place where Victor grew up, before the mask or the throne. His history makes indifference a less convincing reading than possessiveness. He can take a threat to an ordinary Latverian seriously and still take that same person’s dissent as a personal insult.', cite: 0 },
      { text: 'The comics don’t describe everyday Latverian life in a single consistent register. Some stories foreground stability and loyalty, others foreground surveillance, fear and coercion. Both tellings expose the same weakness: there’s no independent guarantee of security if it depends on one ruler deciding who deserves it.' },
      { text: 'Think back to the failed experiment. Doom would rather be entirely responsible for fixing the world than admit that someone else has a right to tell him how. His generosity and his authoritarianism come from that same idea of responsibility. It’s why the care can be real without making the arrangement just.' },
    ],
    more: 'Battleworld in Secret Wars is that bargain on a much larger scale: Doom saves what survives, and then insists that no one can question the form in which he saved it.',
  },
  reed: {
    title: 'Reed offers him an unbearable alternative',
    intro: 'Because Reed saw Victor make a mistake before the world knew him as Doom. That’s the immediate reason. But after everything we’ve said about Latveria, Reed’s real offense looks deeper: he can imagine sharing responsibility without surrendering it.',
    body: [
      { text: 'The accident gives Doom a simple story to tell himself: Reed interfered, so Reed is to blame. Reed doesn’t need to be secretly malicious for that story to work. In fact, an ordinary effort to help might be more humiliating. It means Victor was wrong, and someone thought him capable of listening.', cite: 1 },
      { text: 'Reed isn’t an uncomplicated moral opposite. He can be arrogant, secretive, and too certain his intelligence entitles him to make decisions for others. The distinction is that the Fantastic Four can push back, and their story can continue afterward. Doom tends to experience contradiction as disloyalty.' },
      { text: 'Secret Wars brings that contrast to a point. Doom’s survival plan is an astonishing accomplishment. But when Reed challenges the way he used that power, the final contest isn’t about who can hit harder. It asks whether Doom can admit someone else might have used it better.', cite: 4 },
      { text: 'Reed can be wrong and remain Reed Richards. To Victor, being wrong threatens the idea of Doom itself.', quote: true },
    ],
    trail: true, more: 'The ending of Secret Wars (2015) is a particularly revealing place to read that argument in full.',
  },
  'reed-profile': { title: 'Why Reed is Doom’s mirror', intro: 'Reed Richards and Victor von Doom start with a dangerous similarity: both can see solutions that no one around them even considers possible. The difference is less about genius than about who can question it.', portrait: 'reed', cite: 1, body: [{ text: 'The Fantastic Four is a family as well as a team. Sue, Ben and Johnny can tell Reed when a technically elegant solution misses something human. Doom also makes alliances, but they tend to last only as long as his final authority is unchallenged.' }], trail: true },
  secret: { title: 'Secret Wars puts the argument on a world stage', intro: 'In the 2015 series, the multiverse collapses. Doom preserves pieces of it as Battleworld, with himself at the center. It’s worth taking his achievement seriously before asking what it cost.', cite: 4, body: [{ text: 'Battleworld is salvation on the condition that survivors live inside Doom’s version of order. Reed’s challenge isn’t that making something out of the wreckage was easy. It’s that the people who survive ought to have a future outside the savior’s design.' }], trail: true },
  beyonders: { title: 'The Beyonders and the end of the multiverse', intro: 'In the lead-up to Secret Wars (2015), the Beyonders are beings outside the familiar multiverse whose experiment precipitates its collapse. Doom’s response to them is one of the things that turns an apparently unanswerable cosmic problem into Battleworld.', cite: 4, body: [{ text: 'The plural is worth noticing. The group in this story shouldn’t be treated as interchangeable with the lone Beyonder readers met in the original 1984 Secret Wars. Marvel revisits the connection, but the two stories give it very different dramatic jobs.' }], trail: true },
  tribunal: { title: 'The Living Tribunal isn’t a king', intro: 'In the comics, the Living Tribunal is a cosmic arbiter concerned with the balance of realities. Where Doom tries to impose his will on a world, the Tribunal is meant to judge conflicts whose consequences exceed any one universe.', body: [{ text: 'The Beyonders’ defeat of the Tribunal in the run-up to Secret Wars signals the scale of what’s breaking: even a being charged with maintaining cosmic order can’t stand outside the crisis and fix it.' }], trail: true },
  venom: { title: 'Venom began with a rejection', intro: 'Before Venom was an antihero, the name belonged to two beings who felt wronged by Spider-Man. Peter Parker rejects a living costume; it finds Eddie Brock, and each gives the other a language for their anger.', portrait: 'venom', cite: 2, body: [{ text: 'The turn toward antihero works because the partnership becomes more interesting than its grudge. Read Lethal Protector (1993) for a version of Eddie determined to protect people he considers overlooked, even when his idea of protection remains unsettling. The Sony films keep the uneasy partnership but don’t inherit this comics origin scene for scene.' }] },
  surfer: { title: 'The herald who stopped looking away', intro: 'Norrin Radd agrees to serve Galactus to save Zenn-La. Becoming the Silver Surfer solves one immediate, terrible problem: his home will live. It also forces him to make that same calculation again and again, only for worlds he doesn’t know.', portrait: 'surfer', cite: 5, body: [{ text: 'On Earth, his encounter with Alicia Masters helps him see the people whose futures his work takes away. Defying Galactus is not simply a change of allegiance. It’s a refusal to decide that everyone outside his own world counts for less. That’s Norrin’s comics story; the cinematic Shalla-Bal is a different interpretation of the herald.' }] },
  wanda: { title: 'Two ways to tell Wanda’s story', intro: 'Both versions of Wanda Maximoff explore power shaped by grief. The comics often give that power a longer history of magical study and reinvention; the films and series build a more tightly connected arc around her family and Westview.', body: [{ heading: 'One character, different histories', text: 'Earth-616’s comics Wanda has decades of revised origins, friendships and training. Screen Wanda’s path from WandaVision to Multiverse of Madness belongs to the MCU. Putting them side by side makes it easier to see where an adaptation is making its own choices, rather than resolving a contradiction.', cite: 6, art: ['wanda', 'wanda-film'] }, { text: 'The film’s Darkhold plot is a specific adaptation choice. It should not be read as a summary of what the character always does in the comics.', cite: 3 }] },
  multiverse: { title: 'Which Earth are we talking about?', intro: 'A continuity is the history a story inherits. The principal Marvel Comics setting is called Earth-616; the original Ultimate comics start in a different setting, Earth-1610.', body: [{ text: 'Multiverse of Madness also calls the principal MCU reality Earth-616. The number doesn’t make the films and comics a single timeline. Start with the medium using the label, then look for evidence that the particular stories are connected.', cite: 3 }] },
  compare: { title: 'Same characters, different histories', intro: 'A Marvel film can retain a character’s central dilemma without importing the events that first created it in the comics. Wanda is an especially clear example.', body: [{ text: 'Comics Wanda’s history spans multiple retellings and a long relationship with chaos magic. Screen Wanda’s story uses Westview and her grief over Vision to center a particular arc of its own.', cite: 3, art: ['wanda', 'wanda-film'] }] },
  'doom-film': { title: 'Don’t assume every Doom shares an origin', intro: 'The lab accident and Reed’s warning are part of Victor’s familiar comics origin. The earlier Fantastic Four films revise it substantially, and neither film continuity should automatically be treated as the MCU’s history.', cite: 0, body: [{ art: ['doom', 'doom-screen', 'doom-emperor'], text: 'These studies trace three very different roles: the comics’ armored sovereign, the screen adaptation’s antagonist tied to the team’s origin, and the God Emperor who treats an entire world as his to keep. The shared mask doesn’t make these histories interchangeable.' }] },
  'venom-film': { title: 'Venom at the edge of the MCU', intro: 'Eddie Brock’s solo films take place in Sony’s Spider-Man universe. No Way Home briefly brings him into the MCU; it doesn’t make the events of his own films part of the MCU’s main timeline.' },
  greeting: { intro: 'Hey. Where do you want to start? I can take you from Doctor Doom’s rivalry with Reed to the collapse of the Marvel multiverse.' },
  unknown: { intro: 'I don’t have a prepared answer for that in this prototype. Try asking about Doom, Reed, Venom, Silver Surfer, or Wanda—or follow Doom’s trail into Secret Wars.' },
}
export function identify(text: string, recent?: Topic): Topic {
  const film = /\bmcu\b|cinema|film|movie|on screen/i.test(text)
  if (/^(hi|hello|hey)[\s!.]*$/i.test(text)) return 'greeting'
  if (/living tribunal/i.test(text)) return 'tribunal'
  if (/beyonder/i.test(text)) return 'beyonders'
  if (/secret wars|battleworld/i.test(text)) return 'secret'
  if (/latveria|genuinely care/i.test(text)) return 'latveria'
  if (/hate reed|rivalry|blame reed/i.test(text)) return 'reed'
  if (/scarlet witch|wanda/i.test(text)) return 'wanda'
  if (/silver surfer|galactus|norrin/i.test(text)) return 'surfer'
  if (/venom|symbiote|eddie brock/i.test(text)) return film ? 'venom-film' : 'venom'
  if (/\bdoom\b/i.test(text)) return film ? 'doom-film' : 'doom'
  if (/\breed\b|\brichards\b|mister fantastic/i.test(text)) return 'reed-profile'
  if (/compar|differ|adaptation|comics and|comics vs/i.test(text)) return 'compare'
  if (/multiverse|timelines?|alternate|earth[- ]?616/i.test(text)) return 'multiverse'
  if (/tell me more|continue|elaborate|more detail/i.test(text) && recent) return recent
  return 'unknown'
}
