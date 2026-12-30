'use strict';
/* Play the film so far: the best take of every section, one after the other. */

let film = null;  // {place} while it runs: where we are in filmSections()

// not ranked yet: then a complete take, whichever comes first
function bestTakeOf(sectionId) {
  const g = groups(sectionId);
  return (g.ranked[0] || g.open.find(t => t.complete !== 'maybe') || g.open[0])?.id;
}

// not in the film: sections that are not in the script, and lines that the take of another section already holds
const filmSections = () => data.sections.filter(s => !s.extra && !coveredBy(s, bestTakeOf)).map(s => s.id);

function toggleFilm() {
  if (film) {
    film = null;
    player.next = null;
    player.pause();
    $('#film').textContent = 'Play the film so far';
    return;
  }
  const list = filmSections();
  if (!list.some(bestTakeOf)) return toast('No takes yet');
  show('judge');
  film = { list, place: Math.max(0, list.indexOf(currentSection)) };
  $('#film').textContent = 'Stop the film';
  playFilm();
}

// plays the section it is at, and goes on to the next one at the end
function playFilm() {
  const running = film;
  if (!running) return;
  const { list } = running;
  while (running.place < list.length && !bestTakeOf(list[running.place])) running.place++;
  if (running.place >= list.length) return toggleFilm();

  currentSection = list[running.place];
  pickTake(bestTakeOf(currentSection), true);
  $('.sec.on')?.scrollIntoView({ block: 'nearest' });
  const next = list.slice(running.place + 1).find(bestTakeOf);
  if (next) player.prepare(take(bestTakeOf(next)));
  player.next = () => {
    if (film !== running) return;
    running.place++;
    playFilm();
  };
}
