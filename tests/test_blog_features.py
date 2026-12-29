from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone
from PIL import Image

from blog.models import Category, Post, User

pytestmark = pytest.mark.django_db


@pytest.fixture
def author():
    return User.objects.create_user('writer', password='Test-9264-frog')


@pytest.fixture
def category():
    return Category.objects.create(title='Книги', slug='books')


@pytest.fixture
def post(author, category):
    return Post.objects.create(
        author=author, category=category, title='Роман', text='Текст',
        pub_date=timezone.now(),
    )


def test_post_workflow(client, author, category, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    url = '/posts/create/'
    assert client.get(url).url.startswith('/auth/login/')
    client.force_login(author)
    image = BytesIO()
    Image.new('RGB', (2, 2)).save(image, 'PNG')
    data = dict(title='История', text='Начало', category=category.pk,
                pub_date='2099-01-01T10:00')
    response = client.post(url, {
        **data, 'image': SimpleUploadedFile('book.png', image.getvalue()),
    })
    assert response.url == '/profile/writer/'
    post = Post.objects.get(author=author)
    detail = f'/posts/{post.pk}/'
    guest = Client()
    assert guest.get(detail).status_code == 404
    assert post.title not in guest.get(response.url).content.decode()
    assert post.title in client.get(response.url).content.decode()
    assert client.get(detail).status_code == 200
    data['pub_date'] = '2020-01-01T10:00'
    assert client.post(detail + 'edit/', data).url == detail
    for path in ('/', '/category/books/', response.url, detail):
        assert post.image.url in guest.get(path).content.decode()
    guest.force_login(User.objects.create_user('other'))
    assert guest.post(detail + 'edit/', data).url == detail
    assert guest.post(detail + 'delete/').status_code == 404
    assert post.text in client.get(detail + 'delete/').content.decode()
    client.post(detail + 'delete/')
    assert not Post.objects.filter(pk=post.pk).exists()


def test_comments(client, author, post):
    url = f'/posts/{post.pk}/'
    assert client.post(url + 'comment/').status_code == 302
    assert not post.comments.exists()
    client.force_login(author)
    for text in ('первый', 'второй'):
        assert client.post(url + 'comment/', {'text': text}).url == url
    first, second = post.comments.all()
    assert [first.text, second.text] == ['первый', 'второй']
    assert 'Комментарии (2)' in client.get('/').content.decode()
    edit = url + f'edit_comment/{first.pk}/'
    delete = url + f'delete_comment/{first.pk}/'
    other = Client()
    other.force_login(User.objects.create_user('other'))
    assert other.post(edit, {'text': 'замена'}).status_code == 404
    assert other.post(delete).status_code == 404
    client.post(edit, {'text': 'изменён'})
    assert 'изменён' in client.get(delete).content.decode()
    client.post(delete)
    assert list(post.comments.all()) == [second]


def test_pages(client, author, category):
    Post.objects.bulk_create([
        Post(author=author, title=str(i), category=category,
             pub_date=timezone.now()) for i in range(11)
    ])
    for url in ('/', '/profile/writer/', '/category/books/'):
        first = client.get(url).context['page_obj']
        second = client.get(url + '?page=2').context['page_obj']
        assert len(first) == 10 and len(second) == 1
        assert first[0].title == '10'


def test_account(client, settings, tmp_path):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.filebased.EmailBackend'
    settings.EMAIL_FILE_PATH = tmp_path
    password = 'Test-9264-frog'
    assert client.post('/auth/registration/', {
        'username': 'reader', 'password1': password, 'password2': password,
    }).url == '/auth/login/'
    assert client.post('/auth/login/', {
        'username': 'reader', 'password': password,
    }).url == '/'
    email = 'reader@example.com'
    assert client.post('/edit_profile/', {
        'username': 'reader2', 'email': email,
    }).url == '/profile/reader2/'
    client.post('/auth/logout/')
    client.post('/auth/password_reset/', {'email': email})
    assert len(list(tmp_path.iterdir())) == 1


def test_errors(client, settings):
    settings.DEBUG = False
    assert b'404' in client.get('/missing/').content
    csrf = Client(enforce_csrf_checks=True).post('/auth/login/')
    assert csrf.status_code == 403 and b'403' in csrf.content


def test_server_error(client, settings, monkeypatch):
    settings.DEBUG = False
    client.raise_request_exception = False

    def fail():
        raise RuntimeError('Test error')

    monkeypatch.setattr('blog.views.visible_posts', fail)
    response = client.get('/')
    assert response.status_code == 500 and b'500' in response.content
