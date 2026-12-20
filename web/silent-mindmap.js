// Concatenated after the frozen mindmap-video.js by the local renderer.
export function mountSilentMindmap(root,plan){
  const movie=mountCompleteMindmap(root,plan);
  if(!plan.voiced)root.querySelector('.voiced-map-footer').lastElementChild.textContent='无配音 · 阅读节奏';
  return movie;
}
