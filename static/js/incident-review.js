(function initIncidentReview(){
  const panel=document.querySelector("[data-incident-review]");
  if(!panel)return;
  const feedback=panel.querySelector("[data-review-feedback]");
  const note=panel.querySelector("#incidentReviewNote");
  const label=panel.querySelector("[data-review-state-label]");
  const buttons=[...panel.querySelectorAll("[data-review-choice]")];
  const csrf=document.querySelector('meta[name="csrf-token"]')?.content;
  if(!csrf){feedback.textContent="Security token is unavailable. Refresh this page and try again.";feedback.classList.add("is-error");return;}
  buttons.forEach(button=>button.addEventListener("click",async()=>{
    const state=button.dataset.reviewChoice;
    const operatorNote=(note?.value||"").trim();
    if(state==="SUSPECTED"&&!operatorNote){feedback.textContent="Add a brief evidence-based operator note before marking this report suspected.";feedback.className="review-feedback is-error";note?.focus();return;}
    buttons.forEach(item=>item.disabled=true);
    feedback.textContent="Saving the human verification decision…";feedback.className="review-feedback";
    try{
      const response=await fetch("/api/incidents/"+encodeURIComponent(panel.dataset.incidentId)+"/review",{method:"POST",headers:{"Content-Type":"application/json","Accept":"application/json","X-CSRFToken":csrf},body:JSON.stringify({review_state:state,note:operatorNote}),cache:"no-store"});
      const data=await response.json().catch(()=>({}));
      if(!response.ok||!data.success)throw new Error(data.message||"Could not save the verification decision.");
      panel.dataset.reviewState=state;
      label.textContent=state;label.className="review-state-pill review-state-"+state.toLowerCase();
      feedback.textContent="Decision saved. Refreshing the incident audit history…";feedback.className="review-feedback is-success";
      window.location.reload();
    }catch(error){feedback.textContent=error.message||"Network error. Please retry.";feedback.className="review-feedback is-error";buttons.forEach(item=>item.disabled=false);}
  }));
})();
