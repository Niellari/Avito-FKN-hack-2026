
    const slides = document.querySelectorAll('.slide');
    const currentEl = document.getElementById('current');
    const totalEl = document.getElementById('total');
    const progressEl = document.getElementById('progress');
    const prevBtn = document.getElementById('prevBtn');
    const nextBtn = document.getElementById('nextBtn');

    let current = 0;
    const total = slides.length;
    totalEl.textContent = total;

    function updateSlide() {
      slides.forEach((slide, i) => {
        slide.classList.remove('active', 'prev');
        if (i === current) {
          slide.classList.add('active');
        } else if (i < current) {
          slide.classList.add('prev');
        }
      });
      currentEl.textContent = current + 1;
      progressEl.style.width = ((current + 1) / total * 100) + '%';
      prevBtn.disabled = current === 0;
      nextBtn.disabled = current === total - 1;
    }

    function changeSlide(dir) {
      const next = current + dir;
      if (next >= 0 && next < total) {
        current = next;
        updateSlide();
      }
    }

    document.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowRight' || e.key === ' ' || e.key === 'PageDown') {
        e.preventDefault();
        changeSlide(1);
      } else if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
        e.preventDefault();
        changeSlide(-1);
      } else if (e.key === 'Home') {
        e.preventDefault();
        current = 0;
        updateSlide();
      } else if (e.key === 'End') {
        e.preventDefault();
        current = total - 1;
        updateSlide();
      }
    });

    // Touch support
    let touchStartX = 0;
    let touchEndX = 0;

    document.addEventListener('touchstart', (e) => {
      touchStartX = e.changedTouches[0].screenX;
    }, { passive: true });

    document.addEventListener('touchend', (e) => {
      touchEndX = e.changedTouches[0].screenX;
      const diff = touchStartX - touchEndX;
      if (Math.abs(diff) > 50) {
        changeSlide(diff > 0 ? 1 : -1);
      }
    }, { passive: true });

    updateSlide();

// Дополнения: постоянная пропорция 16:9, ссылки на слайды и полный экран.
function fitDeck(){document.documentElement.style.setProperty('--scale',Math.min(innerWidth/1600,innerHeight/900));}
addEventListener('resize',fitDeck);fitDeck();
function fromHash(){const n=Number(location.hash.slice(1));if(n>=1&&n<=total){current=n-1;updateSlide();}}
addEventListener('hashchange',fromHash);fromHash();
const originalUpdate=updateSlide;
updateSlide=function(){originalUpdate();history.replaceState(null,'','#'+(current+1));
 document.body.classList.toggle('cover-active',current===0);
 slides.forEach((s,i)=>s.setAttribute('aria-hidden',i===current?'false':'true'));
};
updateSlide();
document.addEventListener('keydown',e=>{if(e.key.toLowerCase()==='f'){
 if(document.fullscreenElement)document.exitFullscreen();else document.documentElement.requestFullscreen();
}});
