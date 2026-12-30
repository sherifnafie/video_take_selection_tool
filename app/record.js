'use strict';
/* To record: every section that still needs something, and planned shots. Follows the choices by itself. */

// why this section has to be recorded: [text, colour], or null if it is fine
function whyRecord(s) {
  const g = groups(s.id);
  const usable = [...g.ranked, ...g.open];
  const elsewhere = takesElsewhere(s);
  if (sectionChoice(s.id).retake) {
    return g.fresh.length ? ['New takes are in, not judged yet', 'nw'] : ['You marked it for retake', 'w'];
  }
  if (coveredBy(s) || (elsewhere.length && !usable.length)) return null;
  if (!usable.length) return [g.trash.length ? 'All takes are in the trash' : 'Nothing recorded', 'b'];
  if (!usable.some(t => t.complete !== 'maybe' || t.rank)) return ['Only maybe incomplete takes', 'w'];
  if (s.cam && ![...usable, ...elsewhere].some(t => t.src.kind !== 'sound')) return ['Meant for camera, only sound so far', ''];
  return null;
}

const SHOT_STATES = { none: ['not filmed yet', 'b'], some: ['filmed', 'g'] };

function drawRecord() {
  const places = new Map();  // where you stand -> [{s, why, colour}]
  let count = 0;
  for (const s of data.sections) {
    const why = whyRecord(s);
    if (!why) continue;
    const place = s.cam ? s.place || 'To camera' : 'Voice only';
    if (!places.has(place)) places.set(place, []);
    places.get(place).push({ s, why: why[0], colour: why[1] });
    count++;
  }

  const row = ({ s, why, colour }) => `
    <tr>
      <td class="why">${chip(why, colour)}</td>
      <td>
        <b>${esc(s.id)}</b> ${esc(planOf(s))}
        ${directionsOf(s) ? `<div class="dir">${esc(directionsOf(s))}</div>` : ''}
        ${sectionChoice(s.id).note ? `<div>Your note: ${esc(sectionChoice(s.id).note)}</div>` : ''}
      </td>
      <td><button data-go="${esc(s.id)}">Open</button></td>
    </tr>`;
  const shot = x => {
    const [text, colour] = SHOT_STATES[x.state] || ['', ''];
    return `
      <tr>
        <td class="why">${chip(x.label || text, colour)}</td>
        <td><b>${esc(x.id)}</b> ${esc(x.name)}<div class="dir">${esc(x.what)}</div></td>
      </tr>`;
  };

  const lead = count
    ? `${count} of ${data.sections.length} sections, sorted by where you stand. This list follows your choices: a section shows up here `
      + 'as soon as you mark it for retake or trash its last take.'
    : data.sections.length ? 'Every section has a take.' : 'The script has no sections yet.';
  let html = `<h2>Still to record</h2><p class="lead">${lead}</p>`;
  if (count) html += '<button id="copyrec">Copy as text</button>';
  for (const [place, rows] of places) html += `<h3>${esc(place)}</h3><table>${rows.map(row).join('')}</table>`;
  if (data.shots?.length) html += `<h3>Shots without a line</h3><table>${data.shots.map(shot).join('')}</table>`;
  $('#record').innerHTML = html;

  const copy = $('#copyrec');
  if (copy) copy.onclick = () => copyRecordList(places);
}

async function copyRecordList(places) {
  const line = ({ s, why }) => {
    const note = sectionChoice(s.id).note;
    return `- ${s.id}: ${planOf(s)} (${why}${note ? '; ' + note : ''})`;
  };
  const text = [...places].map(([place, rows]) => [place, ...rows.map(line)].join('\n')).join('\n\n');
  try {
    await navigator.clipboard.writeText(text);
    toast('Copied');
  } catch {
    toast('Could not copy');
  }
}
