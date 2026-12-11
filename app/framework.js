/* The framework: the ten steps, in Teresa Torres' order.
 *
 * Source of the order: "Opportunity Solution Trees" on producttalk.org, which lists the
 * prerequisites (customer theory, outcome, 3-4 story-based interviews) and then nine steps.
 * The wording below is our own paraphrase. Nothing here is a quote from the book.
 * Numbers marked "app rule" are guard-rails chosen by this app, not by Torres.
 */
(function (root) {
  const CDH = (root.CDH = root.CDH || {});

  CDH.ASSUMPTION_TYPES = [
    { key: 'desirability', label: 'Desirability', ask: 'Will customers want this?' },
    { key: 'viability', label: 'Viability', ask: 'Is it good for the business?' },
    { key: 'feasibility', label: 'Feasibility', ask: 'Can we build and run it?' },
    { key: 'usability', label: 'Usability', ask: 'Can customers actually use it?' },
    { key: 'ethical', label: 'Ethical', ask: 'Could it cause harm?' },
  ];

  CDH.TEST_METHODS = [
    'Customer interview (assumption-focused)', 'One-question or short survey', 'Unmoderated prototype test',
    'Moderated prototype / usability test', 'Fake door or landing-page test', 'Concierge / manual delivery',
    'Data analysis of existing behavior', 'Technical spike / proof of concept', 'Expert or legal review', 'Other',
  ];

  CDH.LEVELS = ['low', 'medium', 'high'];

  CDH.APP_RULES = {
    minInterviews: 3,        // Torres: 3-4 story-based interviews before the first tree
    minStoryChars: 200,
    minMoments: 2,
    minOpportunities: 4,
    minAssessed: 2,          // compare and contrast needs at least two candidates
    minIdeas: 6,             // so that choosing three is a real choice
    chosenSolutions: 3,      // Torres: choose three solutions to explore
  };

  CDH.STEPS = [
    {
      key: 'customer', n: 1, short: 'Customer', title: 'Your target customer and value proposition',
      kind: 'Prerequisite 1',
      torres: 'Before you draw a tree you need a theory of who you are serving and what value you plan to offer them. It is a theory, not a fact: the interviews will test it.',
      do: ['Describe the one customer segment you will interview and serve first.', 'Say what value you offer them, in their terms.', 'Say where you will find people to interview every week.'],
      mistakes: ['"Everyone who ..." (no segment)', 'A feature list instead of a value proposition', 'No plan for reaching customers, so interviews never happen'],
    },
    {
      key: 'outcome', n: 2, short: 'Outcome', title: 'Set the outcome at the top of the tree',
      kind: 'Prerequisite 2 · Tree step 1',
      torres: 'The root of the tree is a clearly defined outcome. Torres separates business outcomes (financial health: revenue, churn), product outcomes (a customer behavior or sentiment your team can influence) and traction metrics (adoption of one feature). A product outcome is usually the right scope for discovery. One tree per outcome.',
      do: ['Name the business outcome you are accountable to.', 'Define the product outcome: which customer behavior, measured how, from what baseline to what target, by when.', 'Explain why moving that behavior should move the business outcome.'],
      mistakes: ['An output ("launch X") instead of an outcome', 'A business metric your team has no direct way to influence', 'A traction metric for a single feature', 'No baseline or target'],
    },
    {
      key: 'interviews', n: 3, short: 'Interviews', title: 'Record your story-based customer interviews',
      kind: 'Prerequisite 3',
      torres: 'Opportunities come from customer stories, not from your head. Torres asks for three to four story-based interviews before the first tree: ask for a specific recent time ("Tell me about the last time you ...") and collect what actually happened. And keep interviewing weekly after that.',
      do: ['Run real interviews with real customers outside this app.', 'Record each one here: who, when, the story prompt, and the story in your own notes or transcript.', 'Anonymize names and contact details.'],
      mistakes: ['Asking what customers want or what they would do (opinions, hypotheticals)', 'Leading questions', 'Notes that contain only your conclusions, not what the customer said happened'],
    },
    {
      key: 'opportunities', n: 4, short: 'Opportunity space', title: 'Map the opportunity space',
      kind: 'Tree step 2',
      torres: 'An opportunity is an unmet customer need, pain point or desire, and it must be something you heard in an interview. Structure: draw an experience map of the stories, make its moments your top-level opportunities, group each opportunity under the moment where it happened, then give each branch parent-child and sibling structure. A first draft is enough.',
      do: ['List the moments of the customer experience in order.', 'Add each opportunity in the customer\'s voice, under its moment, with an exact quote from an interview as evidence.', 'Nest narrower opportunities under broader ones.'],
      mistakes: ['A solution in disguise ("I want a dashboard"): ask whether there is more than one way to address it', 'Opportunities you invented without a story', 'Reacting to the most recent interview only'],
    },
    {
      key: 'target', n: 5, short: 'Target', title: 'Choose one target opportunity',
      kind: 'Tree step 3',
      torres: 'Work on one small opportunity at a time. Compare and contrast several opportunities on four sets of factors: opportunity sizing (how many customers, how often), market factors, company factors, and customer factors (how important, how satisfied today). Effort is deliberately left out: solutions have effort, opportunities do not.',
      do: ['Assess at least two candidate opportunities on all four factor sets.', 'Choose exactly one target and say what you give up.'],
      mistakes: ['Ruling out an opportunity because it "looks hard"', 'Choosing the biggest, vaguest opportunity', 'Choosing because of the latest conversation'],
    },
    {
      key: 'ideas', n: 6, short: 'Ideas', title: 'Brainstorm solutions for the target only',
      kind: 'Tree step 4',
      torres: 'Generate solutions only for the target opportunity, not across the whole tree. A solution can be a product, feature, service, workflow, process or documentation. Quantity first, judgment later; ideas from several perspectives beat your first idea.',
      do: ['Write many solution ideas, each addressing the target opportunity.', 'Include at least one that is not a software feature.'],
      mistakes: ['Stopping at the first good idea', 'Ideas that address a different opportunity', 'Judging ideas while generating them'],
    },
    {
      key: 'chosen', n: 7, short: 'Three solutions', title: 'Choose three solutions to explore',
      kind: 'Tree step 5',
      torres: 'Compare and contrast: people make better decisions when they weigh more than one option. Pick three solutions that are meaningfully different, and say why each earns a place.',
      do: ['Select three ideas.', 'For each: why is it worth testing, and how is it different from the other two?'],
      mistakes: ['Three variations of the same idea', 'Picking only the idea you already love'],
    },
    {
      key: 'assumptions', n: 8, short: 'Assumptions', title: 'Surface and rank the assumptions',
      kind: 'Tree step 6',
      torres: 'Every solution rests on assumptions. Walk through the story of a customer using the solution, step by step, to surface them. Look at five types: desirability, viability, feasibility, usability and ethical. Then rank each by how important it is to the solution\'s success and how much evidence you already have. Important and unsupported assumptions are the ones to test first.',
      do: ['Write the story map of each solution.', 'List assumptions per type, or say why a type has none.', 'Rate importance and existing evidence honestly.', 'Select the riskiest assumptions to test, at least one per solution.'],
      mistakes: ['Only one desirability assumption ("they will want it")', 'Rating evidence as high with nothing to point to', 'Testing the idea instead of the assumption'],
    },
    {
      key: 'tests', n: 9, short: 'Test design', title: 'Design a test for each riskiest assumption',
      kind: 'Tree step 7',
      torres: 'Test the assumption, not the whole idea, with the smallest test that can change your mind. Decide what you will count as success before you see any data, so the result cannot be bent to favor your idea.',
      do: ['Pick a method and describe exactly what you will do and with whom.', 'Write the success criteria now, with a number or a clear observable.'],
      mistakes: ['A test that cannot fail', 'Criteria written after the results', 'Building the whole solution to find out'],
    },
    {
      key: 'results', n: 10, short: 'Results', title: 'Record real results and decide',
      kind: 'Tree step 8-9',
      torres: 'Run the tests, record what actually happened, and compare it with your criteria. Then evaluate each solution and decide: throw ideas away and generate new ones, refine one that is good enough for delivery, or conclude you cannot deliver on the opportunity and choose a new target.',
      do: ['Record what you observed, with the date.', 'Mark each assumption supported, refuted or inconclusive.', 'Decide per solution, then decide the next move for the tree.'],
      mistakes: ['Reporting what you hoped to see', 'Calling an inconclusive result a win', 'Building without deciding'],
    },
  ];

  CDH.stepIndex = (key) => CDH.STEPS.findIndex((s) => s.key === key);
})(typeof window !== 'undefined' ? window : globalThis);
