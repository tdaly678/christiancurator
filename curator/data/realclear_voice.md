# RealClear headline voice: style guide for the title rewriter

RealClear never writes "Writer Argues". In 599 current headlines from 12 RealClear sites, no headline
credits a claim to a generic writer, author, columnist or pastor, and the verbs argues, contends,
insists, writes and suggests do not appear once. The byline under each headline names the writer, so
the headline states the claim or names the subject and stops.

This guide drives `curator/title_rewriter.py`. The rewriter loads the two marked blocks below
(`PROMPT-RULES` and `PROMPT-EXAMPLES`) into its prompt, and `attribution_scaffold_rejection()` enforces
the ban. It supersedes the old prompt line "When the piece argues an opinion, credit it to the writer",
which produced 12 "Writer / Author / Pastor Argues" headlines out of 41 rewrites on Dec 6, 2026.

## The study

Date: December 6, 2026. Every headline below was read from a public RealClear page that day. The raw
list, with site, byline, section and source address, is in `curator/data/realclear_headlines_sample.json`.

| Site | Headlines | Source |
|------|-----------|--------|
| RealClearPolitics | 54 | https://www.realclearpolitics.com/ (front page) and /index.xml |
| RealClearReligion | 27 | https://www.realclearreligion.org/index.xml |
| RealClearWorld | 66 | https://www.realclearworld.com/index.xml |
| RealClearDefense | 50 | https://www.realcleardefense.com/ (front page) and /index.xml |
| RealClearMarkets | 118 | https://www.realclearmarkets.com/index.xml |
| RealClearInvestigations | 72 | https://www.realclearinvestigations.com/index.xml |
| RealClearScience | 56 | https://www.realclearscience.com/index.xml |
| RealClearHealth | 43 | https://www.realclearhealth.com/index.xml |
| RealClearPolicy | 37 | https://www.realclearpolicy.com/index.xml |
| RealClearEducation | 36 | https://www.realcleareducation.com/index.xml |
| RealClearHistory | 28 | https://www.realclearhistory.com/index.xml |
| RealClearBooks | 12 | https://www.realclearbooks.com/index.xml |

The total is 599 unique headlines. A headline carried by two sites is counted once, under the first
site read.

Limits of the sample. The front pages of Religion, World, Investigations, History, Education, Policy
and Science answered 403 with a script challenge, so those sites were read from their `index.xml`
feeds, which the sites serve openly. `realclearreligion.com` is a parked domain; the live host is
`realclearreligion.org`. RealClearEnergy did not answer. The feeds mix the day's AM and PM updates
with standing sections (editorials, speeches, research) that hold older items; 259 of the 599 come
from an AM update, a PM update or a front page. One test item ("test_WP_title") was removed.

## Key findings

- Headlines are short. The median is 7 words and 45 characters (mean 7.1 words, range 2 to 18). Nine
  in ten run 4 to 10 words, and 99% are 12 words or fewer.
- No headline uses generic attribution. "Writer", "author", "columnist", "pastor", "essay" and "op-ed"
  never appear as the subject of a saying verb. The verbs argues, contends, insists, writes and
  suggests appear in 0 of 599 headlines.
- Opinion is stated flat, with no credit. "Aaron Rodgers Violated the Code" and "Jensen Huang Deserves
  the Hook" are columns. The reader learns whose opinion it is from the byline line ("Daniel J.
  Mahoney, The American Mind").
- Many opinion headlines are noun phrases with a point of view: "The Slow Death of MAHA", "Ro
  Khanna's Counterfeit Populism", "Quebec's Shameful Crackdown on Religious Expression". 86 headlines
  (14%) open with The, A or An.
- Why, How and What open 61 headlines (10%): 32 How, 18 Why, 11 What. Most carry no question mark:
  "Why Texas Turned Blue", "How We Can Afford Affordability".
- Questions end 66 headlines (11%), and each names a real dispute: "Should John Bolton Go To Jail?",
  "Is Nvidia Too Big To Fail?", "Why Does God Let Bad Things Happen?".
- A colon appears in 45 headlines (7.5%). The usual form is a topic, then the claim or label: "New
  York's Problem: Too Little Capitalism, Not Too Much". A source may stand before the colon: "Study:
  School Cellphone Bans Help Plug the Leak", "MIT Professor: Anthropic Staff Talk of Overthrowing US".
- Saying verbs belong to news. 13 headlines (2.2%) use Says, Warns, Claims or Urge, and in every one
  the subject is a newsmaker, a body or a group in the news, in first position: "Bernanke Says Crisis
  Damage Likely To Be Long Lasting", "GAO Warns Pentagon Acquisition Reforms Moving Too Slow",
  "Teachers Using AI Say It Frees Up Time". One headline carries a trailing tag, and it reports a
  court's act: "Ohio State Likely Violated Free Speech, Judge Rules".
- Should and must are rare (13 headlines, 2.2%). Five are questions ("Should John Bolton Go To
  Jail?") and eight are demands the piece itself makes: "Congress Must Pass the Fix Our Forests Act",
  "Antitrust Must Go". Imperatives occur too: "Don't Idealize 'Homogenous' Societies", "Beware
  'Slopaganda'".
- No headline has an exclamation point. Title Case throughout, with short words usually in lowercase.
  Proper names are everywhere, and diction is plain: Is, Was, Shows, Faces, Wins.

## Real examples

Opinion stated as a claim:

- "Aaron Rodgers Violated the Code" (RealClearPolitics)
- "National Popular Vote Movement Is a Trojan Horse Undermining Our Republic" (RealClearPolitics)
- "Feasting Without Fasting Makes You Sick" (RealClearReligion, from Christianity Today)
- "Brexit Is, at Bottom, About Self-Rule" (RealClearWorld)
- "Medicaid Work Requirements Are Good for Recovering Addicts" (RealClearPolicy)
- "The Republican Party Is Waiting Out Trump" (RealClearPolicy)
- "Lab-Grown Meat Can Be Halal and Kosher" (RealClearReligion)

Opinion as a noun phrase:

- "The Slow Death of MAHA" (RealClearPolitics)
- "Quebec's Shameful Crackdown on Religious Expression" (RealClearReligion)
- "The Poverty of a Productive Life" (RealClearReligion)
- "Patriarch Kirill's Theology of War" (RealClearReligion)
- "The Media's Eternal 'Far-Right' Trope" (RealClearPolicy)
- "The Strange Intimacy of Grand Theft Auto VI" (RealClearBooks)

Why, How and What:

- "Why Texas Turned Blue" (RealClearPolitics)
- "Why Europe's Progressive Left Is Dying Out" (RealClearWorld)
- "How Americans Feel About the Holidays" (RealClearReligion, from Pew Research Center)
- "How Derek Chauvin Became America's Scapegoat" (RealClearPolicy)
- "What Henry Kissinger Taught Me" (RealClearWorld)

Questions:

- "Why Does God Let Bad Things Happen?" (RealClearReligion)
- "Should John Bolton Go To Jail?" (RealClearPolitics)
- "Can David Lisnard Save France?" (RealClearWorld)

Colon titles:

- "John Brown: The Man Who Haunts America" (RealClearHistory)
- "No Patron, No Kabul: The Taliban Model in Africa" (RealClearWorld)
- "Study: School Cellphone Bans Help Plug the Leak" (RealClearEducation)
- "Trump Warns Iran: 'Nice Doesn't Usually Work'" (RealClearPolitics)

News, with a named newsmaker as the subject:

- "Vatican Finds 'Exploding' Caseload of Nuns, Friars Abused By Superiors" (RealClearReligion)
- "Anglican Archbishop Steve Wood Guilty on One Count" (RealClearReligion)
- "Saudi Arabia Says This Year's Hajj Pilgrimage Will Return to Pre-COVID Levels" (RealClearReligion)
- "Trudeau Claims India Was Involved in Killing of Sikh Leader in Canada" (RealClearReligion)
- "GAO Warns Pentagon Acquisition Reforms Moving Too Slow" (RealClearDefense)
- "Army Set to Execute Nidal Hasan by Firing Squad" (RealClearDefense)

## Two kinds of attribution

Attribution scaffolding is banned. It is a generic figure plus a saying verb, used to hold an opinion
at arm's length: "Writer Argues", "Author Says", "Columnist Contends", "Pastor Warns", "Essay Argues",
"Op-ed Claims", "Critics Say". A trailing tag is the same thing with a name in it: "Pixar Movies
Reveal Truths About Human Nature, Docter Argues". RealClear has no headline of either kind.

News attribution is allowed. A named person or body does or says something newsworthy, the name
comes first, and the verb is a news verb: "Bernanke Says ...", "GAO Warns ...", "Trudeau Claims ...",
"Court Rules ...", "Pastor Fired After ...". The colon form is allowed too: "Mohler: Christian Schools
Face a Hiring Crisis". The name must be in the original title or summary (the fact guards check it).

The validator draws the line this way. It rejects

1. a generic figure followed by a saying verb, anywhere in the headline (Writer, Author, Columnist,
   Essay, Op-ed, Pastor, Editor, Reviewer, Theologian, Commentator, Analyst, Scholar, Critic,
   Observer and their plurals, except "Pastors", who are a news subject in survey stories);
2. a trailing ", Someone Argues" tag with any saying verb, whoever is named;
3. the verbs argues, contends, insists and opines in any position, because RealClear does not use
   them, unless the publisher's own title does.

It allows "Name Says", "Name Warns", "Name Claims" and "Name Urges" in first position, "Name: claim",
and act verbs such as Rules, Finds, Votes and Fires.

## Hard rules

1. Never use attribution scaffolding. The validator returns `REWRITE_ATTRIBUTION_SCAFFOLD`, the
   rewriter retries once, and a second failure shows the publisher's cleaned title.
2. State an opinion one of four ways: the claim itself, a Why or How headline, a noun phrase with a
   point of view, or a colon title. A question is a fifth way when the piece poses a real dispute.
3. Do not add should, must, ought or need to. The publisher's own should or must may stay, and so may
   an imperative. A rewrite that adds one is still rejected (`REWRITE_UNCREDITED_OPINION`), and the
   fix is to drop the word, never to append a credit.
4. Keep the publisher's title when it already reads this way. "Thanksgiving Is Just the Start" needs
   no rewrite.
5. Write 5 to 10 words, never more than 12.
6. Use Title Case, no exclamation point, no emoji, no dashes, no ALL CAPS shout.
7. Every fact guard still applies: no new names, no invented "report" or "study", no question turned
   into a statement, nothing the title and summary do not say.

## Compact rules (loaded into the prompt)

The rewriter prompt reads everything between the two markers, so edit the rules here.

<!-- PROMPT-RULES:START -->
- Make a claim or name the subject, as RealClear does: state what happened, or state the piece's own claim directly ("Churches Are Losing Their Civic Role"). A question is fine only when it names a real dispute.
- The byline under the headline already names the writer, so the headline never credits the claim to anyone generic. Never write "Writer Argues", "Author Says", "Pastor Warns", "Columnist Contends", "Essay Argues" or "Critics Say", and never end a headline with a ", Name Argues" tag. Never use the verbs argues, contends or insists.
- A publisher title that already states a claim or names its subject in plain words comes back unchanged ("Thanksgiving Is Just the Start"). Rewrite only a title that is vague, a bare label, promo or outside this voice. Take the claim from the title first and the summary second, and never headline a side detail from the summary.
- For an opinion or a contested claim, pick one of these forms: the claim itself ("Feasting Without Fasting Makes You Sick"), a Why or How headline ("Why the Church Needs Fewer Programs"), a noun phrase with a point of view ("The Quiet Collapse of Mainline Giving"), or a colon title ("Mainline Giving: The Quiet Collapse").
- Do not add should, must, ought or need to. Keep one only when the original title uses it. An imperative original may stay imperative.
- A named person or body may be the subject only when the summary reports what they said or did, with the name first and a news verb ("Mohler Says ...", "Court Rules ...") or a colon ("Mohler: ...").
- Understated, not punchy: no hype, no teasers, no cliffhangers, no "here's why"
- Use specific nouns and verbs from the article (not "discusses," "explores," or "looks at")
- Name the person, church, court or body when the summary does
- Between 5 and 10 words, never more than 12
- Title Case, no ALL CAPS words except acronyms such as SBC or PCA
- No exclamation points, emoji, em dashes or en dashes
- No issue, episode or volume numbers, and no dates
- No promo or launch copy (out now, now available, pre-order, giveaway, subscribe)
- No newsletter or first person voice (my week, what I'm reading, a note to readers)
- No listicles ("5 Ways", "7 Reasons", "10 Things")
- No review labels ("Review:", "A Review of")
<!-- PROMPT-RULES:END -->

## Prompt examples (loaded into the prompt)

<!-- PROMPT-EXAMPLES:START -->
  Original: "Reflections on the Role of the Church in Modern Society"
  (summary says churches are losing their civic role)
  RealClear: "Churches Are Losing Their Civic Role"

  Original: "Some Thoughts on Our Church Calendar"
  (summary says churches run too many programs)
  RealClear: "Why the Church Needs Fewer Programs"

  Original: "On Mainline Giving"
  (summary says giving has fallen for a decade with little notice)
  RealClear: "The Quiet Collapse of Mainline Giving"

  Original: "The World and Everything in It: November 3, 2026"
  (summary leads with a Supreme Court hearing on a religious charter school)
  RealClear: "Supreme Court Weighs Faith-Based Charter School Case"

  Original: "5 Things Every Pastor Should Know About AI"
  RealClear: "What Every Pastor Should Know About AI"

  Original: "What will we remember in the afterlife?"
  RealClear: "What Will Believers Remember in the Afterlife?"

  Original: "Thanksgiving Is Just the Start"
  RealClear: "Thanksgiving Is Just the Start"
<!-- PROMPT-EXAMPLES:END -->

## Good and bad for Christian Curator

Each pair uses a publisher title shown on Dec 6, 2026. The bad line is the rewrite that ran.

| Publisher title | Bad (ran Dec 6) | Good |
|-----------------|-----------------|------|
| Do Not Limit Your Engagement with Scripture to Your "Quiet Time" | Believers Should Engage Scripture Beyond Personal Quiet Time, Writer Argues | Scripture Belongs Beyond the Quiet Time |
| Read Well to Live Well | Good Stories Shape Moral Character, Writer Argues | Why Good Stories Shape Moral Character |
| Hope for Gen-Z's Dating Crisis | Gen-Z Faces Historic Rates of Permanent Singlehood, Writer Argues | Hope for Gen-Z's Dating Crisis |
| Thanksgiving Is Just the Start | Praise Surpasses Thanksgiving in Focusing on God's Character, Pastor Argues | Thanksgiving Is Just the Start |
| Don't Let Influencers Make a Fool Out of You | Teens Should Limit Social Media Influencer Consumption, Author Argues | Don't Let Influencers Make a Fool of You |
| Ben Shapiro's Confession Is a Flawed Step Forward | Ben Shapiro's Confession Falls Short as Conservative Art, Writer Argues | Ben Shapiro's Confession Is a Flawed Step Forward |
| The Good Exercise of Thanksgiving | Gratitude Strengthens the Soul, Writer Argues | Gratitude Strengthens the Soul |
| The Depressing Reality of Religion's Obsolescence | Christian Smith Argues Traditional American Faith Is in Demise | Christian Smith: Traditional American Faith Is in Demise |
| Pete Docter on What Pixar Movies Teach Us About Being Human | Pixar Movies Reveal Truths About Human Nature, Docter Argues | What Pixar Movies Teach Us About Being Human |

Three of the nine good headlines are the publisher's own. That is the right outcome when the title
already states a claim in plain words.
