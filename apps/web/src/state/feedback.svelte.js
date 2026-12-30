const SHOWN_MS = 5000;

/** Short messages about what just happened, and questions before what cannot be undone. */
class Feedback {
  toast = $state.raw(null);
  question = $state.raw(null);
  #timer = null;

  show(text, isProblem = false) {
    clearTimeout(this.#timer);
    this.toast = { text, isProblem };
    this.#timer = setTimeout(() => {
      this.toast = null;
    }, SHOWN_MS);
  }

  /** Run something and tell the user if it fails. Returns whether it worked. */
  async attempt(task, success) {
    try {
      await task();
    } catch (error) {
      this.show(error.message, true);
      return false;
    }
    if (success) this.show(success);
    return true;
  }

  /** @param {{ title: string, text: string, action: string }} question @returns {Promise<boolean>} */
  confirm(question) {
    return new Promise((resolve) => {
      this.question = {
        ...question,
        answer: (isYes) => {
          this.question = null;
          resolve(isYes);
        },
      };
    });
  }
}

export const feedback = new Feedback();
